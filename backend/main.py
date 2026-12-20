from contextlib import asynccontextmanager
from datetime import datetime
from decimal import Decimal
import os
from pathlib import Path
import re

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database import Base, engine, get_db
from backend.export import build_trip_workbook
from backend.models import (
    Expense,
    ExpenseItem,
    ExpenseShare,
    ItemAssignment,
    Member,
    Settlement,
    Trip,
)
from backend.schemas import (
    ActivityRead,
    BuyerTotal,
    ExpenseCreate,
    ExpenseRead,
    MemberCreate,
    MemberRead,
    NetTotal,
    PayerTotal,
    SettlementCreate,
    SettlementRead,
    SuggestedTransfer,
    TripCreate,
    TripDetail,
    TripRead,
    TripSummary,
)
from backend.split import (
    ItemizedLine,
    aggregate_expense_totals,
    calculate_balances,
    calculate_itemized_split,
    minimum_transfers,
    repayment_limit,
    shares_sum_to_total,
    split_amount,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="Trip Expense Splitter API", lifespan=lifespan)
api_router = APIRouter()
configured_origins = os.getenv(
    "ALLOWED_ORIGINS", os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")
)
allowed_origins = [
    origin.strip() for origin in configured_origins.split(",") if origin.strip()
]
render_origin = os.getenv("RENDER_EXTERNAL_URL")
if render_origin and render_origin not in allowed_origins:
    allowed_origins.append(render_origin)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def invalid_request_handler(
    _request: Request, error: RequestValidationError
) -> JSONResponse:
    messages = []
    for issue in error.errors():
        location = ".".join(str(part) for part in issue["loc"] if part != "body")
        message = issue["msg"].removeprefix("Value error, ")
        messages.append(f"{location}: {message}" if location else message)
    return JSONResponse(status_code=400, content={"detail": " ".join(messages)})


def _trip_or_404(db: Session, trip_id: int) -> Trip:
    trip = db.get(Trip, trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found.")
    return trip


def _members_for_trip(db: Session, trip_id: int) -> list[Member]:
    return db.scalars(
        select(Member).where(Member.trip_id == trip_id).order_by(Member.id)
    ).all()


def _check_members_belong_to_trip(
    db: Session, trip_id: int, member_ids: list[int]
) -> None:
    found = set(
        db.scalars(
            select(Member.id).where(
                Member.trip_id == trip_id,
                Member.id.in_(member_ids),
            )
        ).all()
    )
    if found != set(member_ids):
        raise HTTPException(
            status_code=400,
            detail="Every selected friend must belong to this trip.",
        )


@api_router.get("/trips", response_model=list[TripRead])
def list_trips(db: Session = Depends(get_db)):
    return db.scalars(
        select(Trip).order_by(Trip.created_at.desc(), Trip.id.desc())
    ).all()


@api_router.post("/trips", response_model=TripRead, status_code=status.HTTP_201_CREATED)
def create_trip(payload: TripCreate, db: Session = Depends(get_db)):
    with db.begin():
        trip = Trip(name=payload.name)
        db.add(trip)
        db.flush()
    return trip


@api_router.get("/trips/{trip_id}", response_model=TripDetail)
def get_trip(trip_id: int, db: Session = Depends(get_db)):
    trip = _trip_or_404(db, trip_id)
    return TripDetail(
        id=trip.id,
        name=trip.name,
        created_at=trip.created_at,
        members=_members_for_trip(db, trip_id),
    )


@api_router.get("/trips/{trip_id}/members", response_model=list[MemberRead])
def list_members(trip_id: int, db: Session = Depends(get_db)):
    _trip_or_404(db, trip_id)
    return _members_for_trip(db, trip_id)


def _member_has_activity(db: Session, trip_id: int, member_id: int) -> bool:
    has_paid = db.scalar(
        select(Expense.id)
        .where(Expense.trip_id == trip_id, Expense.paid_by == member_id)
        .limit(1)
    )
    has_share = db.scalar(
        select(ExpenseShare.expense_id)
        .join(Expense, Expense.id == ExpenseShare.expense_id)
        .where(Expense.trip_id == trip_id, ExpenseShare.member_id == member_id)
        .limit(1)
    )
    has_item_assignment = db.scalar(
        select(ItemAssignment.item_id)
        .join(ExpenseItem, ExpenseItem.id == ItemAssignment.item_id)
        .join(Expense, Expense.id == ExpenseItem.expense_id)
        .where(Expense.trip_id == trip_id, ItemAssignment.member_id == member_id)
        .limit(1)
    )
    has_repayment = db.scalar(
        select(Settlement.id)
        .where(
            Settlement.trip_id == trip_id,
            or_(
                Settlement.from_member == member_id,
                Settlement.to_member == member_id,
            ),
        )
        .limit(1)
    )
    return any((has_paid, has_share, has_item_assignment, has_repayment))


@api_router.delete(
    "/trips/{trip_id}/members/{member_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_member(trip_id: int, member_id: int, db: Session = Depends(get_db)):
    with db.begin():
        _trip_or_404(db, trip_id)
        member = db.scalar(
            select(Member).where(Member.trip_id == trip_id, Member.id == member_id)
        )
        if member is None:
            raise HTTPException(status_code=404, detail="Friend not found in this trip.")
        if _member_has_activity(db, trip_id, member_id):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Unable to remove friend: they have paid for or owe something "
                    "in this trip."
                ),
            )
        db.delete(member)


@api_router.delete("/trips/{trip_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_trip(trip_id: int, db: Session = Depends(get_db)):
    with db.begin():
        trip = _trip_or_404(db, trip_id)
        db.delete(trip)


@api_router.post(
    "/trips/{trip_id}/members",
    response_model=MemberRead,
    status_code=status.HTTP_201_CREATED,
)
def add_member(trip_id: int, payload: MemberCreate, db: Session = Depends(get_db)):
    try:
        with db.begin():
            _trip_or_404(db, trip_id)
            duplicate = db.scalar(
                select(Member.id).where(
                    Member.trip_id == trip_id,
                    func.lower(Member.name) == payload.name.lower(),
                )
            )
            if duplicate is not None:
                raise HTTPException(
                    status_code=400,
                    detail="A friend with that name is already in this trip.",
                )
            member = Member(trip_id=trip_id, name=payload.name)
            db.add(member)
            db.flush()
    except IntegrityError as error:
        constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
        if (
            constraint == "uq_members_trip_name_ci"
            or "uq_members_trip_name_ci" in str(error.orig)
        ):
            raise HTTPException(
                status_code=400,
                detail="A friend with that name is already in this trip.",
            ) from error
        raise
    return member


@api_router.post(
    "/trips/{trip_id}/expenses",
    response_model=ExpenseRead,
    status_code=status.HTTP_201_CREATED,
)
def create_expense(
    trip_id: int, payload: ExpenseCreate, db: Session = Depends(get_db)
):
    try:
        with db.begin():
            _trip_or_404(db, trip_id)
            trip_members = _members_for_trip(db, trip_id)
            member_ids = [member.id for member in trip_members]
            if payload.paid_by not in member_ids:
                raise HTTPException(
                    status_code=400, detail="Payer must be a friend in this trip."
                )
            if not member_ids:
                raise HTTPException(
                    status_code=400,
                    detail="Add at least one friend before recording expenses.",
                )

            itemized = None
            if payload.split_mode == "equal":
                if payload.total is None:
                    raise HTTPException(status_code=400, detail="A total is required.")
                participants = member_ids
                total = payload.total
            elif payload.split_mode == "subset":
                if payload.total is None:
                    raise HTTPException(status_code=400, detail="A total is required.")
                participants = payload.participants or []
                _check_members_belong_to_trip(db, trip_id, participants)
                total = payload.total
            else:
                item_payloads = payload.items or []
                participants = [
                    member_id
                    for item in item_payloads
                    for member_id in item.member_ids
                ]
                _check_members_belong_to_trip(db, trip_id, list(set(participants)))
                itemized = calculate_itemized_split(
                    [
                        ItemizedLine(
                            name=item.name,
                            price=item.price,
                            gst_percent=item.gst_percent,
                            member_ids=item.member_ids,
                        )
                        for item in item_payloads
                    ]
                )
                total = itemized.total

            if not participants:
                raise HTTPException(
                    status_code=400,
                    detail="At least one friend must be included in the split.",
                )
            shares = (
                split_amount(total, participants)
                if itemized is None
                else itemized.shares
            )
            if not shares_sum_to_total(shares, total):
                raise HTTPException(
                    status_code=400,
                    detail=f"Shares must sum exactly to total ({total:.2f}).",
                )
            if itemized is not None:
                for item_total, item_share in zip(
                    itemized.item_totals, itemized.item_shares
                ):
                    if not shares_sum_to_total(item_share, item_total):
                        raise HTTPException(
                            status_code=400,
                            detail="Item shares do not sum to the item total.",
                        )

            expense = Expense(
                trip_id=trip_id,
                title=payload.title,
                paid_by=payload.paid_by,
                total=total,
            )
            db.add(expense)
            db.flush()

            if itemized is not None:
                for item, item_total in zip(payload.items or [], itemized.item_totals):
                    expense_item = ExpenseItem(
                        expense_id=expense.id,
                        name=item.name,
                        price=item.price,
                        gst_percent=item.gst_percent,
                    )
                    db.add(expense_item)
                    db.flush()
                    db.add_all(
                        ItemAssignment(item_id=expense_item.id, member_id=member_id)
                        for member_id in item.member_ids
                    )

            db.add_all(
                ExpenseShare(
                    expense_id=expense.id,
                    member_id=member_id,
                    share=share,
                )
                for member_id, share in shares.items()
            )
            db.flush()
    except IntegrityError as error:
        raise HTTPException(
            status_code=400,
            detail="Expense data conflicts with this trip and could not be saved.",
        ) from error
    return expense


@api_router.delete("/expenses/{expense_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_expense(expense_id: int, db: Session = Depends(get_db)):
    with db.begin():
        expense = db.get(Expense, expense_id)
        if expense is None:
            raise HTTPException(status_code=404, detail="Expense not found.")
        db.delete(expense)


@api_router.get("/trips/{trip_id}/summary", response_model=TripSummary)
def get_summary(trip_id: int, db: Session = Depends(get_db)):
    _trip_or_404(db, trip_id)
    members = _members_for_trip(db, trip_id)
    member_by_id = {member.id: member for member in members}
    member_ids = [member.id for member in members]
    expenses = db.scalars(
        select(Expense)
        .where(Expense.trip_id == trip_id)
        .order_by(Expense.created_at, Expense.id)
    ).all()
    expense_ids = [expense.id for expense in expenses]
    share_rows = (
        db.scalars(
            select(ExpenseShare).where(ExpenseShare.expense_id.in_(expense_ids))
        ).all()
        if expense_ids
        else []
    )
    totals = aggregate_expense_totals(
        member_ids,
        [(expense.paid_by, expense.total) for expense in expenses],
        [(row.member_id, row.share) for row in share_rows],
    )
    paid = totals.paid_totals
    shares = totals.share_totals

    activity: list[ActivityRead] = []
    for expense in expenses:
        activity.append(
            ActivityRead(
                id=expense.id,
                date=expense.created_at,
                description=expense.title,
                type="Expense",
                paid_by=member_by_id[expense.paid_by].name,
                amount=expense.total,
                expense_id=expense.id,
            )
        )

    settlements = db.scalars(
        select(Settlement)
        .where(Settlement.trip_id == trip_id)
        .order_by(Settlement.created_at, Settlement.id)
    ).all()
    for settlement in settlements:
        activity.append(
            ActivityRead(
                id=settlement.id,
                date=settlement.created_at,
                description=(
                    f"{member_by_id[settlement.from_member].name} repaid "
                    f"{member_by_id[settlement.to_member].name}"
                ),
                type="Repayment",
                paid_by=member_by_id[settlement.from_member].name,
                amount=settlement.amount,
            )
        )
    activity.sort(key=lambda entry: (entry.date, entry.id, entry.type))

    settlement_entries = [
        (row.from_member, row.to_member, row.amount) for row in settlements
    ]
    balances = calculate_balances(member_ids, paid, shares, settlement_entries)
    transfers = minimum_transfers(balances)

    return TripSummary(
        trip_id=trip_id,
        total_spend=totals.total_spend,
        activity=activity,
        payers=[
            PayerTotal(
                member_id=member.id,
                name=member.name,
                total_paid=paid[member.id],
            )
            for member in members
        ],
        buyers=[
            BuyerTotal(
                member_id=member.id,
                name=member.name,
                total_share=shares[member.id],
            )
            for member in members
        ],
        nets=[
            NetTotal(
                member_id=member.id,
                name=member.name,
                paid=paid[member.id],
                share=shares[member.id],
                net=balances[member.id],
                status=(
                    "gets_back"
                    if balances[member.id] > Decimal("0.00")
                    else "owes" if balances[member.id] < Decimal("0.00") else "settled"
                ),
            )
            for member in members
        ],
        suggested_transfers=[
            SuggestedTransfer(
                from_member=transfer.from_member,
                from_name=member_by_id[transfer.from_member].name,
                to_member=transfer.to_member,
                to_name=member_by_id[transfer.to_member].name,
                amount=transfer.amount,
            )
            for transfer in transfers
        ],
    )


@api_router.get("/trips/{trip_id}/export")
def export_trip(trip_id: int, db: Session = Depends(get_db)):
    trip = _trip_or_404(db, trip_id)
    summary = get_summary(trip_id, db)
    settlements = db.scalars(
        select(Settlement).where(Settlement.trip_id == trip_id)
    ).all()
    repayment_adjustments = {
        member.id: Decimal("0.00") for member in _members_for_trip(db, trip_id)
    }
    for settlement in settlements:
        repayment_adjustments[settlement.from_member] += settlement.amount
        repayment_adjustments[settlement.to_member] -= settlement.amount

    workbook = build_trip_workbook(
        trip.name,
        datetime.now(),
        summary,
        repayment_adjustments,
    )
    filename = re.sub(r"[^A-Za-z0-9._-]+", "_", trip.name).strip("._-") or "trip"
    return Response(
        content=workbook.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}.xlsx"'},
    )


@api_router.post(
    "/trips/{trip_id}/settlements",
    response_model=SettlementRead,
    status_code=status.HTTP_201_CREATED,
)
def create_settlement(
    trip_id: int, payload: SettlementCreate, db: Session = Depends(get_db)
):
    try:
        with db.begin():
            summary = get_summary(trip_id, db)
            member_nets = {net.member_id: net.net for net in summary.nets}
            if payload.from_member not in member_nets or payload.to_member not in member_nets:
                raise HTTPException(
                    status_code=400, detail="Both friends must belong to this trip."
                )
            if payload.from_member == payload.to_member:
                raise HTTPException(
                    status_code=400, detail="A friend cannot repay themselves."
                )
            maximum = repayment_limit(
                member_nets, payload.from_member, payload.to_member
            )
            if maximum == Decimal("0.00"):
                raise HTTPException(
                    status_code=400,
                    detail="The selected friends do not have an outstanding repayment.",
                )
            if payload.amount > maximum:
                raise HTTPException(
                    status_code=400,
                    detail=f"Repayment exceeds the outstanding amount of {maximum:.2f}.",
                )

            settlement = Settlement(
                trip_id=trip_id,
                from_member=payload.from_member,
                to_member=payload.to_member,
                amount=payload.amount,
            )
            db.add(settlement)
            db.flush()
    except IntegrityError as error:
        raise HTTPException(
            status_code=400,
            detail="Repayment data conflicts with this trip and could not be saved.",
        ) from error
    return settlement


app.include_router(api_router, prefix="/api")
app.include_router(api_router, include_in_schema=False)


@app.api_route(
    "/api/{api_path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    include_in_schema=False,
)
def api_not_found(api_path: str):
    raise HTTPException(status_code=404, detail="API endpoint not found.")


frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if frontend_dist.is_dir():
    assets_dir = frontend_dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend-assets")

    @app.get("/{frontend_path:path}", include_in_schema=False)
    def serve_frontend(frontend_path: str):
        requested_file = (frontend_dist / frontend_path).resolve()
        if requested_file.is_relative_to(frontend_dist) and requested_file.is_file():
            return FileResponse(requested_file)
        return FileResponse(frontend_dist / "index.html")
