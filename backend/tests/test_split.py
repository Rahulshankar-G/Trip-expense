from decimal import Decimal

import pytest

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


def test_last_person_absorbs_rounding_difference():
    assert split_amount(Decimal("100.00"), ["a", "b", "c"]) == {
        "a": Decimal("33.33"),
        "b": Decimal("33.33"),
        "c": Decimal("33.34"),
    }


def test_one_person_and_empty_split_edges():
    assert split_amount(Decimal("25.00"), ["only"]) == {
        "only": Decimal("25.00")
    }
    with pytest.raises(ValueError, match="At least one person"):
        split_amount(Decimal("25.00"), [])
    with pytest.raises(ValueError, match="greater than zero"):
        calculate_itemized_split(
            [ItemizedLine("Tea", Decimal("0.00"), Decimal("0"), ["a"])]
        )


def test_itemized_gst_and_assignments_keep_exact_total():
    result = calculate_itemized_split(
        [
            ItemizedLine("Food", Decimal("10.00"), Decimal("10"), ["a", "b", "c"]),
            ItemizedLine("Drink", Decimal("1.00"), Decimal("5"), ["b"]),
        ]
    )
    assert result.item_totals == (Decimal("11.00"), Decimal("1.05"))
    assert result.shares == {
        "a": Decimal("3.67"),
        "b": Decimal("4.72"),
        "c": Decimal("3.66"),
    }
    assert sum(result.shares.values()) == result.total == Decimal("12.05")


def test_itemized_tax_rounds_half_up_to_cents():
    result = calculate_itemized_split(
        [ItemizedLine("Small item", Decimal("0.01"), Decimal("50"), ["a"])]
    )
    assert result.item_totals == (Decimal("0.02"),)
    assert result.shares == {"a": Decimal("0.02")}


def test_share_validation_and_expense_aggregation_use_decimal_rupees():
    assert shares_sum_to_total(
        {
            "a": Decimal("33.33"),
            "b": Decimal("33.33"),
            "c": Decimal("33.34"),
        },
        Decimal("100.00"),
    )
    assert not shares_sum_to_total(
        {"a": Decimal("33.33"), "b": Decimal("33.33"), "c": Decimal("33.33")},
        Decimal("100.00"),
    )
    totals = aggregate_expense_totals(
        ["a", "b"],
        [("a", Decimal("10.00")), ("b", Decimal("5.00"))],
        [("a", Decimal("7.50")), ("b", Decimal("7.50"))],
    )
    assert totals.total_spend == Decimal("15.00")
    assert totals.paid_totals == {"a": Decimal("10.00"), "b": Decimal("5.00")}
    assert totals.share_totals == {"a": Decimal("7.50"), "b": Decimal("7.50")}


def test_required_four_friend_example_has_expected_nets_and_three_transfers():
    itemized = calculate_itemized_split(
        [
            ItemizedLine("Thukpa", Decimal("600.00"), Decimal("5"), ["aarav", "bhavya", "charan"]),
            ItemizedLine("Platter", Decimal("400.00"), Decimal("18"), ["diya"]),
            ItemizedLine(
                "Water",
                Decimal("8.00"),
                Decimal("0"),
                ["aarav", "bhavya", "charan", "diya"],
            ),
        ]
    )
    assert itemized.total == Decimal("1110.00")
    shares = {"aarav": Decimal("100.00"), "bhavya": Decimal("400.00"),
              "charan": Decimal("400.00"), "diya": Decimal("400.00")}
    for member_id, share in itemized.shares.items():
        shares[member_id] += share

    balances = calculate_balances(
        ["aarav", "bhavya", "charan", "diya"],
        {
            "aarav": Decimal("400.00"),
            "bhavya": Decimal("900.00"),
            "charan": Decimal("1110.00"),
        },
        shares,
    )
    assert balances == {
        "aarav": Decimal("88.00"),
        "bhavya": Decimal("288.00"),
        "charan": Decimal("498.00"),
        "diya": Decimal("-874.00"),
    }
    transfers = minimum_transfers(balances)
    assert len(transfers) == 3
    assert sum(transfer.amount for transfer in transfers) == Decimal("874.00")


def test_zero_sum_grouping_reduces_transfer_count():
    transfers = minimum_transfers(
        {
            "a": Decimal("50.00"),
            "b": Decimal("-50.00"),
            "c": Decimal("60.00"),
            "d": Decimal("-60.00"),
            "e": Decimal("10.00"),
            "f": Decimal("-10.00"),
        }
    )
    assert len(transfers) == 3
    assert {transfer.amount for transfer in transfers} == {
        Decimal("10.00"),
        Decimal("50.00"),
        Decimal("60.00"),
    }


def test_over_fifteen_people_uses_greedy_fallback_and_repayment_limit():
    balances = {f"creditor-{index}": Decimal("1.00") for index in range(8)}
    balances.update({f"debtor-{index}": Decimal("-1.00") for index in range(8)})
    transfers = minimum_transfers(balances)
    assert len(transfers) == 8
    assert repayment_limit(
        {"creditor": Decimal("250.00"), "debtor": Decimal("-400.00")},
        "debtor",
        "creditor",
    ) == Decimal("250.00")


def test_everyone_square_needs_no_transfers():
    assert minimum_transfers({"a": Decimal("0.00"), "b": Decimal("0.00")}) == []


def test_balance_total_must_be_zero():
    with pytest.raises(ValueError, match="sum to zero"):
        minimum_transfers({"a": Decimal("10.00"), "b": Decimal("0.00")})
