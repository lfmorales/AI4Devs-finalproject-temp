from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

_CENT = Decimal("0.01")


@dataclass(frozen=True)
class FixedCostShare:
    """A flight that takes part in the fixed cost of its campaign month, with the weight of its share."""

    flight_id: int
    flight_start: date
    contracted_revenue: Decimal


def split_fixed_cost(amount: Decimal, shares: Sequence[FixedCostShare]) -> dict[int, Decimal]:
    """Split the fixed cost of a campaign month between its flights, in proportion to their contracted revenue.

    The work is done in whole cents: each flight takes the floor of its exact share, and the cents left go one by one
    to the flights with the largest remainder, the earliest `flight_start` first and then the lowest flight id on a
    tie, so the parts always add up to the amount. When every flight has a contracted revenue of zero the split is in
    equal parts, with the same rule for the remainder. A flight of zero revenue beside a priced one takes nothing.
    The caller passes only the flights that carry the cost; the order of `shares` does not matter.
    """
    if amount < 0:
        raise ValueError("the fixed cost cannot be negative")
    if amount != amount.quantize(_CENT):
        raise ValueError("the fixed cost has at most two decimals")
    if not shares:
        raise ValueError("at least one flight is needed to carry the fixed cost")
    if len({share.flight_id for share in shares}) != len(shares):
        raise ValueError("a flight cannot appear twice in the split")
    if any(share.contracted_revenue < 0 for share in shares):
        raise ValueError("a contracted revenue cannot be negative")

    # Whole cents as integers; the margin modules use no floor division, so each share comes from divmod.
    cents = int(amount * 100)
    weights = {share.flight_id: int(share.contracted_revenue * 100) for share in shares}
    if sum(weights.values()) == 0:
        weights = {share.flight_id: 1 for share in shares}
    total_weight = sum(weights.values())

    parts: dict[int, int] = {}
    remainders: dict[int, int] = {}
    for share in shares:
        parts[share.flight_id], remainders[share.flight_id] = divmod(cents * weights[share.flight_id], total_weight)
    ranking = sorted(shares, key=lambda share: (-remainders[share.flight_id], share.flight_start, share.flight_id))
    for share in ranking[: cents - sum(parts.values())]:
        parts[share.flight_id] += 1
    return {flight_id: (Decimal(part) / 100).quantize(_CENT) for flight_id, part in parts.items()}
