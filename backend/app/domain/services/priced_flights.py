from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal

from app.domain.services.alert_settings import resolve_setting
from app.domain.services.fixed_cost import FixedCostShare, split_fixed_cost
from app.domain.services.flight_margin import calculate_flight_margin, flight_revenue, rebate_base
from app.domain.services.platform_rate import resolve_platform_rate
from app.domain.services.rebate_engine import calculate_rebates
from app.domain.value_objects.alert_settings import AlertSettings
from app.domain.value_objects.margin import FlightEconomics
from app.domain.value_objects.priced_flight import FlightFacts, PlatformRates, PricedFlight
from app.domain.value_objects.rebate import CounterKey, RebateFlight, RebateSchedule


def price_flights(
    schedules: Sequence[RebateSchedule],
    platform_rates: PlatformRates,
    alert_settings: AlertSettings,
    flights: Sequence[FlightFacts],
    as_of: date,
    opening_positions: Mapping[CounterKey, Decimal] | None = None,
) -> tuple[PricedFlight, ...]:
    """Price flights as of D-1: the rebate engine, the platform rate and the margin, in application order.

    The one function behind both the closing of a month, which writes its output, and the reads of a running
    or pending-close flight, which only return it, so the two cannot diverge. Flights that have not started
    are left out.

    The fixed cost of a campaign month is split between its started flights (`fixed_cost_parts`); every flight pays
    the extra rate of its campaign on its delivered impressions.

    Every started flight carries its target margin, resolved line first from `alert_settings`, and its campaign's
    measurement flag; neither changes any amount.
    """
    rebates = {
        rebate.flight_id: rebate
        for rebate in calculate_rebates(
            schedules,
            [
                RebateFlight(
                    flight_id=facts.flight_id, flight_start=facts.flight_start, flight_end=facts.flight_end,
                    group_id=facts.group_id, agency_id=facts.agency_id, channel=facts.channel, scope=facts.scope,
                    # The billing of a committed flight, the served gross of a target one: the engine and the
                    # counters advance by it without knowing which.
                    revenue=rebate_base(facts), exception=facts.rebate_exception,
                )
                for facts in flights
            ],
            as_of,
            opening_positions,
        )
    }
    parts = fixed_cost_parts([facts for facts in flights if facts.flight_id in rebates])
    priced: list[PricedFlight] = []
    for facts in sorted(flights, key=lambda f: (f.flight_start, f.flight_id)):
        rebate = rebates.get(facts.flight_id)
        if rebate is None:
            continue
        platform = resolve_platform_rate(
            system=platform_rates.system,
            line=platform_rates.by_line.get(facts.campaign_line_id),
            agency=platform_rates.by_agency.get(facts.agency_id),
            campaign_type=platform_rates.by_campaign_type.get(facts.campaign_type_id),
        )
        margin = calculate_flight_margin(
            FlightEconomics(
                flight_start=facts.flight_start, flight_end=facts.flight_end,
                contracted_impressions=facts.contracted_impressions, sale_cpm=facts.sale_cpm,
                delivered_impressions=facts.delivered_impressions, media_cost=facts.media_cost,
                rebate_amount=rebate.rebate, platform_rate=platform.rate,
                delivery_metric=facts.delivery_metric, delivered=facts.delivered,
                volume_commitment=facts.volume_commitment, reported_revenue=facts.reported_revenue,
                buyer_spend=facts.buyer_spend, data_cost=facts.data_cost, carryover=facts.carryover,
                carryover_billable=facts.carryover_billable, adjustment=facts.adjustment,
                extra_rate=facts.extra_rate, fixed_cost=parts.get(facts.flight_id, _NO_PART),
            ),
            as_of,
        )
        target = resolve_setting(
            line=alert_settings.target_margins_by_line.get(facts.campaign_line_id),
            campaign=alert_settings.target_margins_by_campaign.get(facts.campaign_id),
            default=alert_settings.default_target_margin(facts.channel),
        )
        # A campaign never marked is not a measurement campaign.
        measurement_campaign = alert_settings.measurement_by_campaign.get(facts.campaign_id, False)
        priced.append(PricedFlight(facts, rebate, platform, margin, target, measurement_campaign))
    return tuple(priced)


_NO_PART = Decimal("0.00")


def fixed_cost_parts(started: Sequence[FlightFacts]) -> dict[int, Decimal]:
    """The part of the fixed cost of its campaign month that each started flight carries, by flight id.

    The flights of one campaign month share its fixed cost by contracted revenue (`split_fixed_cost`). A flight whose
    month holds a closing header was registered after the closing and takes no part, and neither does a flight of a
    month without a fixed cost: both are absent from the result. A flight that has not started must not be passed.
    """
    by_period: dict[int, list[FlightFacts]] = {}
    for facts in started:
        if not facts.month_closed and facts.fixed_cost > 0:
            by_period.setdefault(facts.campaign_period_id, []).append(facts)
    parts: dict[int, Decimal] = {}
    for period_flights in by_period.values():
        amounts = {facts.fixed_cost for facts in period_flights}
        if len(amounts) != 1:
            raise ValueError("the flights of one campaign month must carry the same fixed cost")
        parts.update(split_fixed_cost(
            amounts.pop(),
            [
                FixedCostShare(
                    flight_id=facts.flight_id, flight_start=facts.flight_start,
                    contracted_revenue=flight_revenue(facts.contracted_impressions, facts.sale_cpm),
                )
                for facts in period_flights
            ],
        ))
    return parts
