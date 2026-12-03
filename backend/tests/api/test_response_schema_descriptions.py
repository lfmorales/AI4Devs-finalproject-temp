"""The volumes of the responses are in the unit of the delivery metric; the schemas say so."""

from pydantic import BaseModel
import pytest

from app.presentation.schemas.campaign_costs import RebateExceptionRequest
from app.presentation.schemas.campaign_status import CampaignStatusResponse, PacingResponse, QualityCheckResponse
from app.presentation.schemas.margin import (
    AppliedRatesResponse,
    CampaignMarginResponse,
    ClosingResponse,
    DeliveryChangeResponse,
    FlightMarginResponse,
    TotalsResponse,
)


@pytest.mark.parametrize(("schema", "field"), [
    (CampaignStatusResponse, "contracted_impressions"),
    (CampaignStatusResponse, "delivered"),
    (PacingResponse, "expected_impressions"),
    (FlightMarginResponse, "contracted_impressions"),
    (FlightMarginResponse, "delivered"),
    (TotalsResponse, "contracted_impressions"),
    (TotalsResponse, "delivered"),
])
def test_a_volume_field_says_it_is_in_the_unit_of_delivery_metric(schema: type[BaseModel], field: str) -> None:
    description = schema.model_fields[field].description

    assert description is not None and "delivery_metric" in description


@pytest.mark.parametrize(("schema", "field"), [
    (FlightMarginResponse, "delivery_change"),
    (DeliveryChangeResponse, "current_margin"),
])
def test_the_current_margin_is_described_as_informative(schema: type[BaseModel], field: str) -> None:
    description = schema.model_fields[field].description

    assert description is not None
    assert "closing's rebate and rates" in description
    assert "cap and billing basis" in description
    assert "today's delivery" in description
    assert "no amount or total adds it" in description


@pytest.mark.parametrize(("schema", "field", "words"), [
    (FlightMarginResponse, "delivery_changed", ("closed", "delivery")),
    (TotalsResponse, "delivery_changed_count", ("delivery_changed",)),
    (ClosingResponse, "closings", ("closing", "month")),
    (FlightMarginResponse, "billable", ("delivery_metric", "four decimals", "target", "custom", "closed before")),
    (FlightMarginResponse, "billing_basis", ("minimum", "delivered", "contracted", "custom", "reported")),
    (DeliveryChangeResponse, "billable_difference", ("four decimals", "target", "closed before")),
    (DeliveryChangeResponse, "billing_difference", ("two decimals", "target", "closed before")),
    # desk-costs
    (FlightMarginResponse, "extra_cost", ("delivered impressions", "extra rate", "two decimals")),
    (FlightMarginResponse, "fixed_cost", ("fixed cost", "campaign month", "two decimals")),
    (TotalsResponse, "extra_cost", ("sum",)),
    (TotalsResponse, "fixed_cost", ("sum",)),
    (AppliedRatesResponse, "extra_rate", ("per thousand", "frozen", "six decimals")),
    (AppliedRatesResponse, "rebate_exception", ("exception", "step 0", "Null")),
    # desk-alerts
    (FlightMarginResponse, "target_margin_pct", ("target margin", "two decimals", "closed", "frozen", "Null")),
    (FlightMarginResponse, "target_margin_source", ("line", "campaign", "default", "Null")),
    (FlightMarginResponse, "target_check", ("measurement_campaign", "no_target", "no_revenue", "insufficient_volume")),
    (FlightMarginResponse, "margin_before_platform_cost", ("margin", "platform cost", "never compared")),
    (FlightMarginResponse, "margin_before_platform_cost_pct", ("revenue", "two decimals", "Null")),
    (TotalsResponse, "target_margin_pct", ("weighted by revenue", "evaluated", "Null")),
    (TotalsResponse, "evaluated_margin_pct", ("evaluated", "revenue", "Null")),
    (TotalsResponse, "target_check", ("below_target", "on_target", "not_evaluated")),
    (TotalsResponse, "target_check_provisional", ("evaluated", "provisional")),
    (TotalsResponse, "below_target_count", ("below_target", "evaluated")),
    (TotalsResponse, "target_evaluated_count", ("on_target", "below_target")),
    (TotalsResponse, "margin_before_platform_cost", ("sum", "platform cost", "never compared")),
    (TotalsResponse, "margin_before_platform_cost_pct", ("revenue", "two decimals", "Null")),
    (CampaignMarginResponse, "measurement_campaign", ("measurement", "in force", "frozen")),
    (DeliveryChangeResponse, "extra_cost_difference", ("frozen extra rate", "two decimals")),
    # An agency with a scale of its own prices its campaigns, and keys their counter, on that scale.
    (RebateExceptionRequest, "mode", ("`schedule`: back to the group's or the agency's scale",)),
    (CampaignStatusResponse, "measurement_campaign", ("measurement campaign", "no check", "in force")),
    (CampaignStatusResponse, "quality_checks", ("one per metric", "line", "threshold")),
    (CampaignStatusResponse, "quality_flag", ("any", "below_threshold")),
    (QualityCheckResponse, "metric", ("ctr", "viewability", "vtr")),
    (QualityCheckResponse, "status", ("below_threshold", "met", "insufficient_volume", "no_measurement_data")),
    (QualityCheckResponse, "value_pct", ("percentage points", "truncated", "two decimals", "null")),
    (QualityCheckResponse, "threshold_pct", ("threshold", "applied", "two decimals")),
    (QualityCheckResponse, "threshold_source", ("line", "campaign", "default")),
    (QualityCheckResponse, "denominator", ("impressions", "measurable", "5,000")),
])
def test_the_new_fields_are_described(schema: type[BaseModel], field: str, words: tuple[str, ...]) -> None:
    description = schema.model_fields[field].description

    assert description is not None and all(word in description for word in words)
