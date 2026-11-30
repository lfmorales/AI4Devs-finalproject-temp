import random
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.domain.services.fixed_cost import FixedCostShare, split_fixed_cost

OCTOBER_FIRST = date(2026, 10, 1)


def _share(flight_id: int, revenue: str, start: date = OCTOBER_FIRST) -> FixedCostShare:
    return FixedCostShare(flight_id=flight_id, flight_start=start, contracted_revenue=Decimal(revenue))


def _three_flights() -> list[FixedCostShare]:
    # 1,000,000 impressions at 5.00, 300,000 OTS at 10.00 and 500,000 impressions at 4.00 euros.
    return [_share(1, "5000.00"), _share(2, "3000.00"), _share(3, "2000.00")]


def test_the_fixed_cost_is_split_in_proportion_to_the_contracted_revenue() -> None:
    parts = split_fixed_cost(Decimal("1000.00"), _three_flights())

    assert parts == {1: Decimal("500.00"), 2: Decimal("300.00"), 3: Decimal("200.00")}


def test_the_cent_left_goes_to_the_largest_remainder() -> None:
    parts = split_fixed_cost(Decimal("100.01"), _three_flights())

    assert parts == {1: Decimal("50.01"), 2: Decimal("30.00"), 3: Decimal("20.00")}


def test_equal_remainders_give_the_cent_to_the_earliest_start_and_then_to_the_lowest_id() -> None:
    shares = [
        _share(7, "1000.00", date(2026, 10, 1)),
        _share(4, "1000.00", date(2026, 10, 1)),
        _share(9, "1000.00", date(2026, 10, 5)),
    ]

    parts = split_fixed_cost(Decimal("100.00"), shares)

    assert parts == {4: Decimal("33.34"), 7: Decimal("33.33"), 9: Decimal("33.33")}


def test_the_earliest_start_wins_a_tie_over_a_lower_id() -> None:
    shares = [_share(1, "1000.00", date(2026, 10, 5)), _share(2, "1000.00", date(2026, 10, 1))]

    parts = split_fixed_cost(Decimal("0.01"), shares)

    assert parts == {1: Decimal("0.00"), 2: Decimal("0.01")}


def test_the_order_of_the_shares_does_not_change_the_parts() -> None:
    shares = [
        _share(7, "1000.00", date(2026, 10, 1)),
        _share(4, "1000.00", date(2026, 10, 1)),
        _share(9, "1000.00", date(2026, 10, 5)),
    ]

    assert split_fixed_cost(Decimal("100.00"), shares) == split_fixed_cost(Decimal("100.00"), shares[::-1])


def test_flights_without_a_price_share_it_in_equal_parts() -> None:
    shares = [_share(1, "0.00"), _share(2, "0.00"), _share(3, "0.00")]

    parts = split_fixed_cost(Decimal("90.00"), shares)

    assert parts == {1: Decimal("30.00"), 2: Decimal("30.00"), 3: Decimal("30.00")}


def test_equal_parts_leave_the_remainder_cents_to_the_earliest_flights() -> None:
    shares = [_share(5, "0.00"), _share(2, "0.00"), _share(3, "0.00")]

    parts = split_fixed_cost(Decimal("100.00"), shares)

    assert parts == {2: Decimal("33.34"), 3: Decimal("33.33"), 5: Decimal("33.33")}


def test_a_flight_without_a_price_takes_nothing_beside_a_priced_one() -> None:
    parts = split_fixed_cost(Decimal("300.00"), [_share(1, "5000.00"), _share(2, "0.00")])

    assert parts == {1: Decimal("300.00"), 2: Decimal("0.00")}


def test_a_single_flight_takes_the_whole_amount() -> None:
    assert split_fixed_cost(Decimal("123.45"), [_share(1, "10.00")]) == {1: Decimal("123.45")}


def test_a_zero_amount_gives_every_flight_zero() -> None:
    assert split_fixed_cost(Decimal("0.00"), _three_flights()) == {
        1: Decimal("0.00"), 2: Decimal("0.00"), 3: Decimal("0.00"),
    }


def test_a_part_has_exactly_two_decimals() -> None:
    parts = split_fixed_cost(Decimal("1000"), _three_flights())

    assert all(part.as_tuple().exponent == -2 for part in parts.values())


@pytest.mark.parametrize("seed", range(200))
def test_the_parts_add_up_exactly_to_the_amount(seed: int) -> None:
    generator = random.Random(seed)
    amount = Decimal(generator.randint(0, 10_000_000)) / 100
    count = generator.randint(1, 12)
    shares = [
        FixedCostShare(
            flight_id=index + 1,
            flight_start=OCTOBER_FIRST + timedelta(days=generator.randint(0, 20)),
            contracted_revenue=Decimal(generator.choice([0, generator.randint(1, 5_000_000)])) / 100,
        )
        for index in range(count)
    ]

    parts = split_fixed_cost(amount, shares)

    assert sum(parts.values()) == amount
    assert set(parts) == {share.flight_id for share in shares}
    assert all(part >= 0 for part in parts.values())


@pytest.mark.parametrize("seed", range(100))
def test_a_part_is_within_one_cent_of_the_exact_share(seed: int) -> None:
    generator = random.Random(seed)
    amount = Decimal(generator.randint(1, 10_000_000)) / 100
    shares = [_share(index + 1, str(Decimal(generator.randint(1, 5_000_000)) / 100)) for index in range(generator.randint(1, 8))]
    total = sum(share.contracted_revenue for share in shares)

    parts = split_fixed_cost(amount, shares)

    for share in shares:
        assert abs(parts[share.flight_id] - amount * share.contracted_revenue / total) < Decimal("0.01") + Decimal("1E-9")


def test_a_negative_amount_is_refused() -> None:
    with pytest.raises(ValueError):
        split_fixed_cost(Decimal("-0.01"), _three_flights())


def test_an_amount_with_a_fraction_of_a_cent_is_refused() -> None:
    with pytest.raises(ValueError):
        split_fixed_cost(Decimal("10.005"), _three_flights())


def test_no_share_is_refused() -> None:
    with pytest.raises(ValueError):
        split_fixed_cost(Decimal("10.00"), [])


def test_a_negative_contracted_revenue_is_refused() -> None:
    with pytest.raises(ValueError):
        split_fixed_cost(Decimal("10.00"), [_share(1, "-1.00")])


def test_the_same_flight_twice_is_refused() -> None:
    with pytest.raises(ValueError):
        split_fixed_cost(Decimal("10.00"), [_share(1, "1.00"), _share(1, "2.00")])
