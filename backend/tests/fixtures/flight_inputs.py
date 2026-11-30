"""Builders for the flight inputs of the margin: the delivery metric and the delivered volume have defaults here, not in the domain.

Left out, a flight counts in impressions and `delivered` is its `delivered_impressions`; it is `committed`, its
reported revenue, buyer's spend and data cost are zero; it has no extra rate and no fixed cost, and its month holds no
closing header, and its campaign has no rebate exception. A flight's campaign month is, left out, one per campaign and calendar month. Production code never relies on that: it always reads them
from the stored line and delivery.
"""

from datetime import date
from decimal import Decimal

from app.domain.value_objects.billing import BillingAdjustment
from app.domain.value_objects.margin import FlightEconomics
from app.domain.value_objects.priced_flight import FlightFacts
from app.domain.value_objects.rebate import RebateException
from app.domain.value_objects.volume_commitment import VolumeCommitment


def flight_economics(
    *,
    flight_start: date,
    flight_end: date,
    contracted_impressions: int,
    sale_cpm: Decimal,
    delivered_impressions: int,
    media_cost: Decimal,
    rebate_amount: Decimal,
    platform_rate: Decimal,
    delivery_metric: str = "impressions",
    delivered: Decimal | None = None,
    volume_commitment: VolumeCommitment = VolumeCommitment.COMMITTED,
    reported_revenue: Decimal = Decimal(0),
    buyer_spend: Decimal = Decimal(0),
    data_cost: Decimal = Decimal(0),
    carryover: int = 0,
    carryover_billable: bool = False,
    adjustment: BillingAdjustment | None = None,
    extra_rate: Decimal = Decimal(0),
    fixed_cost: Decimal = Decimal(0),
) -> FlightEconomics:
    return FlightEconomics(
        flight_start=flight_start, flight_end=flight_end, contracted_impressions=contracted_impressions,
        sale_cpm=sale_cpm, delivered_impressions=delivered_impressions, media_cost=media_cost,
        rebate_amount=rebate_amount, platform_rate=platform_rate, delivery_metric=delivery_metric,
        delivered=Decimal(delivered_impressions) if delivered is None else delivered,
        volume_commitment=volume_commitment, reported_revenue=reported_revenue, buyer_spend=buyer_spend,
        data_cost=data_cost, carryover=carryover, carryover_billable=carryover_billable, adjustment=adjustment,
        extra_rate=extra_rate, fixed_cost=fixed_cost,
    )


def flight_facts(
    *,
    flight_id: int,
    campaign_line_id: int,
    campaign_id: int,
    flight_start: date,
    flight_end: date,
    group_id: int,
    agency_id: int,
    campaign_type_id: int,
    channel: str,
    channel_id: int,
    scope: str,
    contracted_impressions: int,
    sale_cpm: Decimal,
    delivered_impressions: int,
    media_cost: Decimal,
    delivery_metric: str = "impressions",
    delivered: Decimal | None = None,
    volume_commitment: VolumeCommitment = VolumeCommitment.COMMITTED,
    reported_revenue: Decimal = Decimal(0),
    buyer_spend: Decimal = Decimal(0),
    data_cost: Decimal = Decimal(0),
    carryover: int = 0,
    carryover_billable: bool = False,
    adjustment: BillingAdjustment | None = None,
    adjustment_id: int | None = None,
    campaign_period_id: int | None = None,
    month_closed: bool = False,
    fixed_cost: Decimal = Decimal(0),
    fixed_cost_id: int | None = None,
    extra_rate: Decimal = Decimal(0),
    rebate_exception: RebateException | None = None,
    rebate_exception_id: int | None = None,
) -> FlightFacts:
    return FlightFacts(
        flight_id=flight_id, campaign_line_id=campaign_line_id, campaign_id=campaign_id, flight_start=flight_start,
        flight_end=flight_end, group_id=group_id, agency_id=agency_id, campaign_type_id=campaign_type_id,
        channel=channel, channel_id=channel_id, scope=scope, contracted_impressions=contracted_impressions,
        sale_cpm=sale_cpm, delivered_impressions=delivered_impressions, media_cost=media_cost,
        delivery_metric=delivery_metric,
        delivered=Decimal(delivered_impressions) if delivered is None else delivered,
        volume_commitment=volume_commitment, reported_revenue=reported_revenue, buyer_spend=buyer_spend,
        data_cost=data_cost, carryover=carryover, carryover_billable=carryover_billable, adjustment=adjustment,
        adjustment_id=adjustment_id,
        campaign_period_id=(
            campaign_id * 1_000_000 + flight_start.year * 100 + flight_start.month
            if campaign_period_id is None else campaign_period_id
        ),
        month_closed=month_closed, fixed_cost=fixed_cost, fixed_cost_id=fixed_cost_id, extra_rate=extra_rate,
        rebate_exception=rebate_exception, rebate_exception_id=rebate_exception_id,
    )
