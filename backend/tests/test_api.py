from decimal import Decimal
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import func, select

from backend.database import SessionLocal, normalize_database_url
from backend.models import (
    Expense,
    ExpenseItem,
    ExpenseShare,
    ItemAssignment,
    Member,
    Settlement,
    Trip,
)


def create_trip_with_members(client):
    trip = client.post("/api/trips", json={"name": "Friends trip"}).json()
    members = [
        client.post(
            f"/api/trips/{trip['id']}/members",
            json={"name": name},
        ).json()
        for name in ["Aarav", "Bhavya", "Charan", "Diya"]
    ]
    return trip, members


def decimal(value):
    return Decimal(str(value))


def test_neon_database_urls_use_psycopg_and_require_ssl():
    url = normalize_database_url(
        "postgres://user@ep-example.neon.tech/trips?sslmode=disable"
    )
    assert url.drivername == "postgresql+psycopg"
    assert url.query["sslmode"] == "require"


def test_trips_members_validation_and_cors(client):
    response = client.post("/api/trips", json={"name": "  "})
    assert response.status_code == 400
    trip, _ = create_trip_with_members(client)
    assert client.get("/api/trips").json()[0]["id"] == trip["id"]
    assert len(client.get(f"/api/trips/{trip['id']}/members").json()) == 4
    duplicate = client.post(
        f"/api/trips/{trip['id']}/members", json={"name": "aarav"}
    )
    assert duplicate.status_code == 400
    cors = client.options(
        "/api/trips",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert cors.status_code == 200
    assert cors.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_expense_modes_summary_transfers_and_decimal_amounts(client):
    trip, members = create_trip_with_members(client)
    trip_id = trip["id"]
    aarav, bhavya, charan, diya = [member["id"] for member in members]

    equal = client.post(
        f"/api/trips/{trip_id}/expenses",
        json={
            "title": "Taxi",
            "paid_by": aarav,
            "total": "400.00",
            "split_mode": "equal",
        },
    )
    assert equal.status_code == 201, equal.text
    subset = client.post(
        f"/api/trips/{trip_id}/expenses",
        json={
            "title": "Dinner",
            "paid_by": bhavya,
            "total": "900.00",
            "split_mode": "subset",
            "participants": [bhavya, charan, diya],
        },
    )
    assert subset.status_code == 201, subset.text
    itemized = client.post(
        f"/api/trips/{trip_id}/expenses",
        json={
            "title": "Itemized lunch",
            "paid_by": charan,
            "split_mode": "itemized",
            "items": [
                {
                    "name": "Thukpa",
                    "price": "600.00",
                    "gst_percent": "5",
                    "member_ids": [aarav, bhavya, charan],
                },
                {
                    "name": "Platter",
                    "price": "400.00",
                    "gst_percent": "18",
                    "member_ids": [diya],
                },
                {
                    "name": "Water",
                    "price": "8.00",
                    "gst_percent": "0",
                    "member_ids": [aarav, bhavya, charan, diya],
                },
            ],
        },
    )
    assert itemized.status_code == 201, itemized.text
    assert decimal(itemized.json()["total"]) == Decimal("1110.00")
    assert "total" in itemized.json()

    with SessionLocal() as db:
        all_shares = db.scalars(
            select(ExpenseShare).where(
                ExpenseShare.expense_id.in_(
                    [equal.json()["id"], subset.json()["id"], itemized.json()["id"]]
                )
            )
        ).all()
        per_expense = {}
        for share in all_shares:
            per_expense[share.expense_id] = (
                per_expense.get(share.expense_id, Decimal("0.00")) + share.share
            )
        assert per_expense == {
            equal.json()["id"]: Decimal("400.00"),
            subset.json()["id"]: Decimal("900.00"),
            itemized.json()["id"]: Decimal("1110.00"),
        }

    summary = client.get(f"/api/trips/{trip_id}/summary").json()
    assert {row["name"]: decimal(row["net"]) for row in summary["nets"]} == {
        "Aarav": Decimal("88.00"),
        "Bhavya": Decimal("288.00"),
        "Charan": Decimal("498.00"),
        "Diya": Decimal("-874.00"),
    }
    assert len(summary["suggested_transfers"]) == 3
    assert decimal(summary["total_spend"]) == Decimal("2410.00")


def test_last_person_gets_rounding_difference_in_api(client):
    trip, members = create_trip_with_members(client)
    response = client.post(
        f"/api/trips/{trip['id']}/expenses",
        json={
            "title": "Shared bill",
            "paid_by": members[0]["id"],
            "total": "100.00",
            "split_mode": "subset",
            "participants": [member["id"] for member in members[:3]],
        },
    )
    assert response.status_code == 201, response.text
    with SessionLocal() as db:
        shares = db.scalars(
            select(ExpenseShare)
            .where(ExpenseShare.expense_id == response.json()["id"])
            .order_by(ExpenseShare.member_id)
        ).all()
    assert [share.share for share in shares] == [
        Decimal("33.33"),
        Decimal("33.33"),
        Decimal("33.34"),
    ]


def test_partial_settlement_updates_balances_and_prevents_overpayment(client):
    trip, members = create_trip_with_members(client)
    trip_id = trip["id"]
    aarav, diya = members[0]["id"], members[3]["id"]
    expense = client.post(
        f"/api/trips/{trip_id}/expenses",
        json={
            "title": "Shared cost",
            "paid_by": aarav,
            "total": "100.00",
            "split_mode": "equal",
        },
    )
    assert expense.status_code == 201
    partial = client.post(
        f"/api/trips/{trip_id}/settlements",
        json={"from_member": diya, "to_member": aarav, "amount": "10.00"},
    )
    assert partial.status_code == 201
    summary = client.get(f"/api/trips/{trip_id}/summary").json()
    assert decimal(summary["nets"][0]["net"]) == Decimal("65.00")
    assert decimal(summary["nets"][3]["net"]) == Decimal("-15.00")

    overpay = client.post(
        f"/api/trips/{trip_id}/settlements",
        json={"from_member": diya, "to_member": aarav, "amount": "15.01"},
    )
    assert overpay.status_code == 400
    zero_repayment = client.post(
        f"/api/trips/{trip_id}/settlements",
        json={"from_member": diya, "to_member": aarav, "amount": "0.00"},
    )
    assert zero_repayment.status_code == 400

    deleted = client.delete(f"/api/expenses/{expense.json()['id']}")
    assert deleted.status_code == 204
    summary = client.get(f"/api/trips/{trip_id}/summary").json()
    assert decimal(summary["total_spend"]) == Decimal("0.00")
    assert decimal(summary["nets"][0]["net"]) == Decimal("-10.00")
    assert decimal(summary["nets"][3]["net"]) == Decimal("10.00")


def test_expense_validation_rejects_bad_totals_and_other_trip_members(client):
    trip, members = create_trip_with_members(client)
    other_trip = client.post("/api/trips", json={"name": "Other trip"}).json()
    other_member = client.post(
        f"/api/trips/{other_trip['id']}/members", json={"name": "Other friend"}
    ).json()
    invalid_total = client.post(
        f"/api/trips/{trip['id']}/expenses",
        json={
            "title": "Invalid",
            "paid_by": members[0]["id"],
            "total": "0.00",
            "split_mode": "subset",
            "participants": [members[1]["id"]],
        },
    )
    assert invalid_total.status_code == 400
    excessive_precision = client.post(
        f"/api/trips/{trip['id']}/expenses",
        json={
            "title": "Too precise",
            "paid_by": members[0]["id"],
            "total": "1.001",
            "split_mode": "equal",
        },
    )
    assert excessive_precision.status_code == 400
    invalid_payer = client.post(
        f"/api/trips/{trip['id']}/expenses",
        json={
            "title": "Wrong payer",
            "paid_by": other_member["id"],
            "total": "1.00",
            "split_mode": "equal",
        },
    )
    assert invalid_payer.status_code == 400
    invalid_participant = client.post(
        f"/api/trips/{trip['id']}/expenses",
        json={
            "title": "Wrong participant",
            "paid_by": members[0]["id"],
            "total": "1.00",
            "split_mode": "subset",
            "participants": [other_member["id"]],
        },
    )
    assert invalid_participant.status_code == 400


def test_deleting_itemized_expense_cascades_and_recalculates(client):
    trip, members = create_trip_with_members(client)
    response = client.post(
        f"/api/trips/{trip['id']}/expenses",
        json={
            "title": "Itemized bill",
            "paid_by": members[0]["id"],
            "split_mode": "itemized",
            "items": [
                {
                    "name": "Meal",
                    "price": "10.00",
                    "gst_percent": "0",
                    "member_ids": [members[0]["id"], members[1]["id"]],
                },
                {
                    "name": "Tea",
                    "price": "2.00",
                    "gst_percent": "0",
                    "member_ids": [members[2]["id"]],
                },
            ],
        },
    )
    assert response.status_code == 201, response.text
    expense_id = response.json()["id"]
    assert client.delete(f"/api/expenses/{expense_id}").status_code == 204

    with SessionLocal() as db:
        assert db.scalar(
            select(func.count()).select_from(ExpenseShare).where(
                ExpenseShare.expense_id == expense_id
            )
        ) == 0
        item_ids = select(ExpenseItem.id).where(ExpenseItem.expense_id == expense_id)
        assert db.scalar(
            select(func.count()).select_from(ExpenseItem).where(
                ExpenseItem.expense_id == expense_id
            )
        ) == 0
        assert db.scalar(
            select(func.count()).select_from(ItemAssignment).where(
                ItemAssignment.item_id.in_(item_ids)
            )
        ) == 0

    summary = client.get(f"/api/trips/{trip['id']}/summary").json()
    assert decimal(summary["total_spend"]) == Decimal("0.00")
    assert all(decimal(net["net"]) == Decimal("0.00") for net in summary["nets"])


def test_missing_records_return_404_and_invalid_settlement_is_400(client):
    assert client.get("/api/trips/99999").status_code == 404
    assert client.get("/api/trips/99999/summary").status_code == 404
    assert client.delete("/api/expenses/99999").status_code == 404

    trip, members = create_trip_with_members(client)
    response = client.post(
        f"/api/trips/{trip['id']}/settlements",
        json={
            "from_member": members[0]["id"],
            "to_member": members[1]["id"],
            "amount": "1.00",
        },
    )
    assert response.status_code == 400
    assert "outstanding repayment" in response.json()["detail"]


def test_built_frontend_is_served_for_trip_deep_links(client):
    index_path = Path(__file__).resolve().parents[2] / "frontend" / "dist" / "index.html"
    if not index_path.is_file():
        import pytest

        pytest.skip("Build the frontend to test client-side route fallback.")
    response = client.get("/trip/12345")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert '<div id="root"></div>' in response.text


def test_remove_inactive_friend_and_reject_member_from_another_trip(client):
    trip, members = create_trip_with_members(client)
    removed = client.delete(
        f"/api/trips/{trip['id']}/members/{members[3]['id']}"
    )
    assert removed.status_code == 204
    remaining = client.get(f"/api/trips/{trip['id']}/members").json()
    assert [member["id"] for member in remaining] == [
        member["id"] for member in members[:3]
    ]

    other_trip = client.post("/api/trips", json={"name": "Other trip"}).json()
    other_member = client.post(
        f"/api/trips/{other_trip['id']}/members", json={"name": "Other friend"}
    ).json()
    wrong_trip = client.delete(
        f"/api/trips/{trip['id']}/members/{other_member['id']}"
    )
    assert wrong_trip.status_code == 404


def test_cannot_remove_a_payer_or_a_friend_who_only_owes(client):
    trip, members = create_trip_with_members(client)
    payer_expense = client.post(
        f"/api/trips/{trip['id']}/expenses",
        json={
            "title": "Taxi",
            "paid_by": members[0]["id"],
            "total": "40.00",
            "split_mode": "equal",
        },
    )
    assert payer_expense.status_code == 201
    payer_removal = client.delete(
        f"/api/trips/{trip['id']}/members/{members[0]['id']}"
    )
    assert payer_removal.status_code == 409
    assert payer_removal.json()["detail"] == (
        "Unable to remove friend: they have paid for or owe something in this trip."
    )

    owing_trip, owing_members = create_trip_with_members(client)
    owing_expense = client.post(
        f"/api/trips/{owing_trip['id']}/expenses",
        json={
            "title": "Dinner",
            "paid_by": owing_members[0]["id"],
            "total": "10.00",
            "split_mode": "subset",
            "participants": [owing_members[1]["id"]],
        },
    )
    assert owing_expense.status_code == 201
    owing_removal = client.delete(
        f"/api/trips/{owing_trip['id']}/members/{owing_members[1]['id']}"
    )
    assert owing_removal.status_code == 409


def test_cannot_remove_friend_who_only_appears_in_a_repayment(client):
    trip, members = create_trip_with_members(client)
    with SessionLocal() as db:
        db.add(
            Settlement(
                trip_id=trip["id"],
                from_member=members[3]["id"],
                to_member=members[0]["id"],
                amount=Decimal("1.00"),
            )
        )
        db.commit()

    response = client.delete(
        f"/api/trips/{trip['id']}/members/{members[3]['id']}"
    )
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Unable to remove friend: they have paid for or owe something in this trip."
    )


def test_deleting_trip_cascades_all_trip_data(client):
    trip, members = create_trip_with_members(client)
    expense = client.post(
        f"/api/trips/{trip['id']}/expenses",
        json={
            "title": "Shared meal",
            "paid_by": members[0]["id"],
            "split_mode": "itemized",
            "items": [
                {
                    "name": "Meal",
                    "price": "100.00",
                    "gst_percent": "0",
                    "member_ids": [members[0]["id"], members[1]["id"]],
                }
            ],
        },
    )
    assert expense.status_code == 201
    repayment = client.post(
        f"/api/trips/{trip['id']}/settlements",
        json={
            "from_member": members[1]["id"],
            "to_member": members[0]["id"],
            "amount": "10.00",
        },
    )
    assert repayment.status_code == 201

    deleted = client.delete(f"/api/trips/{trip['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/trips/{trip['id']}").status_code == 404
    with SessionLocal() as db:
        for model in (
            Trip,
            Member,
            Expense,
            ExpenseShare,
            ExpenseItem,
            ItemAssignment,
            Settlement,
        ):
            assert db.scalar(select(func.count()).select_from(model)) == 0


def test_export_returns_formatted_five_sheet_workbook(client):
    trip = client.post(
        "/api/trips", json={"name": "Goa / weekend!"}
    ).json()
    members = [
        client.post(
            f"/api/trips/{trip['id']}/members", json={"name": name}
        ).json()
        for name in ["Aarav", "Bhavya", "Charan", "Diya"]
    ]
    expense = client.post(
        f"/api/trips/{trip['id']}/expenses",
        json={
            "title": "Shared cost",
            "paid_by": members[0]["id"],
            "total": "100.00",
            "split_mode": "equal",
        },
    )
    assert expense.status_code == 201
    repayment = client.post(
        f"/api/trips/{trip['id']}/settlements",
        json={
            "from_member": members[1]["id"],
            "to_member": members[0]["id"],
            "amount": "10.00",
        },
    )
    assert repayment.status_code == 201

    response = client.get(f"/api/trips/{trip['id']}/export")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert 'filename="Goa_weekend.xlsx"' in response.headers["content-disposition"]
    workbook = load_workbook(BytesIO(response.content), data_only=True)
    assert workbook.sheetnames == ["Summary", "Activity", "Payers", "Buyers", "Net"]

    summary = workbook["Summary"]
    assert summary["B5"].value == 100
    assert summary["B5"].data_type == "n"
    assert summary["B5"].number_format == "#,##0.00"
    assert summary.freeze_panes == "A2"
    assert summary["A1"].fill.fgColor.rgb.endswith("25262E")
    assert summary["A1"].font.color.rgb.endswith("E2E1C8")
    assert summary["A1"].border.top.style == "thin"
    assert summary["B3"].number_format == "DD-MMM-YYYY HH:MM"
    assert summary["B7"].value == "Amount (Rs)"

    net_sheet = workbook["Net"]
    assert net_sheet["D2"].value == 10
    assert net_sheet["E2"].value == "Reduced from net"
    assert net_sheet["F2"].value == 65
    assert net_sheet["G2"].value == "Gets back"
    assert net_sheet["D3"].value == 10
    assert net_sheet["E3"].value == "Added to net"
    assert net_sheet["F3"].value == 15
    assert net_sheet["G3"].value == "Owes"
    for row in net_sheet.iter_rows(min_row=2, min_col=2, max_col=6):
        for cell in row:
            if cell.column != 5:
                assert cell.value >= 0
                assert cell.data_type == "n"
    assert net_sheet.freeze_panes == "A2"
