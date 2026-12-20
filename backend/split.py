"""Decimal money calculations shared by the API and tests."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Hashable, Mapping, Sequence, TypeVar

MemberId = TypeVar("MemberId", bound=Hashable)
CENT = Decimal("0.01")
ZERO = Decimal("0.00")


@dataclass(frozen=True)
class ItemizedLine:
    name: str
    price: Decimal
    gst_percent: Decimal | str | int
    member_ids: Sequence[MemberId]


@dataclass(frozen=True)
class ItemizedSplit:
    total: Decimal
    shares: dict[MemberId, Decimal]
    item_totals: tuple[Decimal, ...]
    item_shares: tuple[dict[MemberId, Decimal], ...]


@dataclass(frozen=True)
class ExpenseTotals:
    total_spend: Decimal
    paid_totals: dict[MemberId, Decimal]
    share_totals: dict[MemberId, Decimal]


@dataclass(frozen=True)
class Transfer:
    from_member: MemberId
    to_member: MemberId
    amount: Decimal


def _decimal(value: Decimal | str | int) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError("Amounts must use decimal values, not floats.")
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError("Amount must be a valid decimal number.") from error
    if not amount.is_finite() or amount != amount.quantize(CENT):
        raise ValueError("Amounts must have at most two decimal places.")
    return amount


def _validate_amount(amount: Decimal | str | int) -> Decimal:
    value = _decimal(amount)
    if value < ZERO:
        raise ValueError("Amount cannot be negative.")
    return value


def split_amount(
    total: Decimal, member_ids: Sequence[MemberId]
) -> dict[MemberId, Decimal]:
    """Round every share but the last; the last person covers the difference."""
    total = _validate_amount(total)
    if not member_ids:
        raise ValueError("At least one person is required for a split.")
    if len(set(member_ids)) != len(member_ids):
        raise ValueError("A person can appear only once in a split.")

    share = (total / len(member_ids)).quantize(CENT, rounding=ROUND_HALF_UP)
    shares = {member_id: share for member_id in member_ids[:-1]}
    shares[member_ids[-1]] = total - sum(shares.values(), ZERO)
    return shares


def shares_sum_to_total(
    shares: Mapping[MemberId, Decimal], total: Decimal
) -> bool:
    try:
        expected = _validate_amount(total)
        values = [_validate_amount(share) for share in shares.values()]
    except ValueError:
        return False
    return sum(values, ZERO) == expected


def aggregate_expense_totals(
    member_ids: Sequence[MemberId],
    expenses: Sequence[tuple[MemberId, Decimal]],
    expense_shares: Sequence[tuple[MemberId, Decimal]],
) -> ExpenseTotals:
    paid = {member_id: ZERO for member_id in member_ids}
    shares = {member_id: ZERO for member_id in member_ids}
    total_spend = ZERO
    for member_id, amount in expenses:
        amount = _validate_amount(amount)
        if member_id not in paid:
            raise ValueError("Expense payer must be part of the trip.")
        paid[member_id] += amount
        total_spend += amount
    for member_id, share in expense_shares:
        share = _validate_amount(share)
        if member_id not in shares:
            raise ValueError("Expense share member must be part of the trip.")
        shares[member_id] += share
    return ExpenseTotals(total_spend, paid, shares)


def calculate_itemized_split(lines: Sequence[ItemizedLine]) -> ItemizedSplit:
    if not lines:
        raise ValueError("At least one item is required.")

    totals: list[Decimal] = []
    item_shares: list[dict[MemberId, Decimal]] = []
    combined: dict[MemberId, Decimal] = {}
    total = ZERO

    for line in lines:
        if not line.name.strip():
            raise ValueError("Item name cannot be empty.")
        price = _validate_amount(line.price)
        if price == ZERO:
            raise ValueError("Item price must be greater than zero.")
        if not line.member_ids:
            raise ValueError(f"Assign at least one person to {line.name}.")
        if len(set(line.member_ids)) != len(line.member_ids):
            raise ValueError("A person can only be assigned to an item once.")

        if isinstance(line.gst_percent, float):
            raise ValueError("GST must use a decimal value, not a float.")
        try:
            gst = Decimal(str(line.gst_percent))
        except (InvalidOperation, ValueError) as error:
            raise ValueError("GST must be a valid percentage.") from error
        if (
            not gst.is_finite()
            or gst < 0
            or gst > 100
            or gst != gst.quantize(CENT)
        ):
            raise ValueError("GST must be between 0 and 100 with at most two decimals.")

        item_total = (price * (1 + gst / 100)).quantize(
            CENT, rounding=ROUND_HALF_UP
        )
        shares = split_amount(item_total, line.member_ids)
        totals.append(item_total)
        item_shares.append(shares)
        total += item_total
        for member_id, share in shares.items():
            combined[member_id] = combined.get(member_id, ZERO) + share

    return ItemizedSplit(total, combined, tuple(totals), tuple(item_shares))


def calculate_balances(
    member_ids: Sequence[MemberId],
    paid_totals: Mapping[MemberId, Decimal],
    share_totals: Mapping[MemberId, Decimal],
    settlements: Sequence[tuple[MemberId, MemberId, Decimal]] = (),
) -> dict[MemberId, Decimal]:
    """Return paid minus share, adjusted for repayments."""
    for member_id in member_ids:
        _validate_amount(paid_totals.get(member_id, ZERO))
        _validate_amount(share_totals.get(member_id, ZERO))
    balances = {
        member_id: paid_totals.get(member_id, ZERO)
        - share_totals.get(member_id, ZERO)
        for member_id in member_ids
    }
    for from_member, to_member, amount in settlements:
        amount = _validate_amount(amount)
        if amount == ZERO:
            raise ValueError("Repayment amount must be greater than zero.")
        if from_member not in balances or to_member not in balances:
            raise ValueError("Settlement members must be part of the balance group.")
        balances[from_member] += amount
        balances[to_member] -= amount
    return balances


def repayment_limit(
    balances: Mapping[MemberId, Decimal],
    from_member: MemberId,
    to_member: MemberId,
) -> Decimal:
    if from_member not in balances or to_member not in balances:
        raise ValueError("Settlement members must be part of the balance group.")
    return min(max(-balances[from_member], ZERO), max(balances[to_member], ZERO))


def _greedy_for_group(
    member_ids: Sequence[MemberId], balances: Mapping[MemberId, Decimal]
) -> list[Transfer]:
    order = {member_id: index for index, member_id in enumerate(member_ids)}
    debtors = sorted(
        (
            (-balance, member_id)
            for member_id, balance in balances.items()
            if balance < ZERO
        ),
        key=lambda entry: (-entry[0], order[entry[1]]),
    )
    creditors = sorted(
        (
            (balance, member_id)
            for member_id, balance in balances.items()
            if balance > ZERO
        ),
        key=lambda entry: (-entry[0], order[entry[1]]),
    )
    transfers: list[Transfer] = []
    debtor_index = creditor_index = 0

    while debtor_index < len(debtors) and creditor_index < len(creditors):
        owed, debtor = debtors[debtor_index]
        credit, creditor = creditors[creditor_index]
        amount = min(owed, credit)
        transfers.append(Transfer(debtor, creditor, amount))
        debtors[debtor_index] = (owed - amount, debtor)
        creditors[creditor_index] = (credit - amount, creditor)
        if owed == amount:
            debtor_index += 1
        if credit == amount:
            creditor_index += 1
    return transfers


def _maximum_zero_sum_groups(
    member_ids: Sequence[MemberId], balances: Mapping[MemberId, Decimal]
) -> list[list[MemberId]]:
    """Partition up to 15 zero-sum balances into the most independent groups."""
    count = len(member_ids)
    size = 1 << count
    subset_sums = [ZERO] * size
    group_counts = [-1] * size
    previous_group = [0] * size
    group_counts[0] = 0

    for mask in range(1, size):
        least_bit = mask & -mask
        bit_index = least_bit.bit_length() - 1
        subset_sums[mask] = (
            subset_sums[mask ^ least_bit] + balances[member_ids[bit_index]]
        )
        submask = mask
        while submask:
            remainder = mask ^ submask
            if (
                submask & least_bit
                and subset_sums[submask] == ZERO
                and group_counts[remainder] >= 0
            ):
                candidate = group_counts[remainder] + 1
                if candidate > group_counts[mask]:
                    group_counts[mask] = candidate
                    previous_group[mask] = submask
            submask = (submask - 1) & mask

    groups: list[list[MemberId]] = []
    mask = size - 1
    while mask:
        group_mask = previous_group[mask]
        if not group_mask:
            raise ValueError("Balances do not form a zero-sum partition.")
        groups.append(
            [
                member_ids[index]
                for index in range(count)
                if group_mask & (1 << index)
            ]
        )
        mask ^= group_mask
    return groups


def minimum_transfers(
    balances: Mapping[MemberId, Decimal], max_group_size: int = 15
) -> list[Transfer]:
    """Settle using largest debtor/creditor first, minimizing groups when feasible."""
    if any(
        not isinstance(value, Decimal) or not value.is_finite()
        for value in balances.values()
    ):
        raise ValueError("Balances must be finite Decimal amounts.")
    if sum(balances.values(), ZERO) != ZERO:
        raise ValueError("Balances must sum to zero before they can be settled.")
    member_ids = [member_id for member_id, amount in balances.items() if amount]
    if not member_ids:
        return []

    if len(member_ids) > max_group_size:
        return _greedy_for_group(member_ids, balances)

    groups = _maximum_zero_sum_groups(member_ids, balances)
    transfers: list[Transfer] = []
    for group in groups:
        group_balances = {member_id: balances[member_id] for member_id in group}
        transfers.extend(_greedy_for_group(group, group_balances))
    return transfers
