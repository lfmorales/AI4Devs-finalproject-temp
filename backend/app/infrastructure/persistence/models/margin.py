"""Margin tables: rebate schedules and brackets, platform rate settings, the rates frozen at closing, the closing
headers with the snapshot of every closed flight, and the costs and rebate exception of a campaign."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.persistence.base import Base

# The type created for campaign_lines.scope; the schedules reuse it and never create it.
_SCOPE = ENUM("national", "international", name="scope_enum", create_type=False)

# Amounts and positions are revenue-sized with up to twelve decimals (an amount times a rate); rates likewise.
_AMOUNT = Numeric(24, 12)
_RATE = Numeric(20, 12)


class RebateScheduleRecord(Base):
    """A bracket table with validity. An agency exception names its agency; empty channel and scope mean any."""

    __tablename__ = "rebate_schedules"
    __table_args__ = (
        CheckConstraint("valid_to IS NULL OR valid_from <= valid_to", name="ck_rebate_schedules_validity_order"),
        # Two schedules of one key never overlap. valid_to is inclusive and an absent one is open-ended; the
        # optional parts of the key are folded to a value so that NULL equals NULL (an enum cast to text is not
        # immutable, so the scope is compared as a null flag plus the enum itself).
        ExcludeConstraint(
            ("holding_group_id", "="),
            (text("coalesce(agency_id, 0)"), "="),
            (text("coalesce(channel_id, 0)"), "="),
            (text("(scope IS NULL)"), "="),
            (text("coalesce(scope, 'national'::scope_enum)"), "="),
            (text("daterange(valid_from, valid_to, '[]')"), "&&"),
            using="gist",
            name="ex_rebate_schedules_key_validity",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    holding_group_id: Mapped[int] = mapped_column(ForeignKey("holding_groups.id"), nullable=False)
    agency_id: Mapped[int | None] = mapped_column(ForeignKey("agencies.id"), nullable=True)
    channel_id: Mapped[int | None] = mapped_column(ForeignKey("channels.id"), nullable=True)
    scope: Mapped[str | None] = mapped_column(_SCOPE, nullable=True)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)


class RebateBracketRecord(Base):
    __tablename__ = "rebate_brackets"
    __table_args__ = (
        UniqueConstraint("rebate_schedule_id", "position", name="uq_rebate_brackets_schedule_position"),
        CheckConstraint("lower >= 0", name="ck_rebate_brackets_lower_not_negative"),
        CheckConstraint("upper IS NULL OR upper > lower", name="ck_rebate_brackets_upper_above_lower"),
        CheckConstraint("rate >= 0", name="ck_rebate_brackets_rate_not_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rebate_schedule_id: Mapped[int] = mapped_column(ForeignKey("rebate_schedules.id"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    lower: Mapped[Decimal] = mapped_column(_AMOUNT, nullable=False)
    upper: Mapped[Decimal | None] = mapped_column(_AMOUNT, nullable=True)
    rate: Mapped[Decimal] = mapped_column(_RATE, nullable=False)


class PlatformRateSettingRecord(Base):
    """One platform rate setting. Rows are only added; the latest of a level and key is the one in force."""

    __tablename__ = "platform_rate_settings"
    __table_args__ = (
        CheckConstraint("level IN ('line', 'agency', 'campaign_type', 'system')", name="ck_platform_rate_settings_level"),
        CheckConstraint(
            "(level = 'line' AND campaign_line_id IS NOT NULL AND agency_id IS NULL AND campaign_type_id IS NULL)"
            " OR (level = 'agency' AND agency_id IS NOT NULL AND campaign_line_id IS NULL AND campaign_type_id IS NULL)"
            " OR (level = 'campaign_type' AND campaign_type_id IS NOT NULL AND campaign_line_id IS NULL"
            " AND agency_id IS NULL)"
            " OR (level = 'system' AND campaign_line_id IS NULL AND agency_id IS NULL AND campaign_type_id IS NULL)",
            name="ck_platform_rate_settings_level_key",
        ),
        CheckConstraint("level = 'system' OR created_by IS NOT NULL", name="ck_platform_rate_settings_author"),
        CheckConstraint("rate_per_thousand >= 0", name="ck_platform_rate_settings_rate_not_negative"),
        Index("ix_platform_rate_settings_level", "level"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    campaign_line_id: Mapped[int | None] = mapped_column(ForeignKey("campaign_lines.id"), nullable=True)
    agency_id: Mapped[int | None] = mapped_column(ForeignKey("agencies.id"), nullable=True)
    campaign_type_id: Mapped[int | None] = mapped_column(ForeignKey("campaign_types.id"), nullable=True)
    rate_per_thousand: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())


class AppliedRateRecord(Base):
    """The rates and rebate frozen for one closed flight. Added once, never changed or deleted."""

    __tablename__ = "applied_rates"
    __table_args__ = (
        # Step 0 is a campaign's rebate exception (desk-costs): it names the exception, and only step 0 does.
        CheckConstraint("ladder_step IN (0, 1, 2, 3, 4, 5, 6, 8)", name="ck_applied_rates_ladder_step"),
        CheckConstraint(
            "(ladder_step = 0) = (campaign_rebate_exception_id IS NOT NULL)",
            name="ck_applied_rates_exception_at_step_zero",
        ),
        CheckConstraint("extra_rate >= 0", name="ck_applied_rates_extra_rate_not_negative"),
        CheckConstraint(
            "zero_reason IS NULL OR zero_reason IN ('no_schedule', 'no_schedule_for_year')",
            name="ck_applied_rates_zero_reason",
        ),
        CheckConstraint("platform_rate >= 0", name="ck_applied_rates_platform_rate_not_negative"),
        CheckConstraint(
            "(revenue_amount IS NULL) = (rebate_base_amount IS NULL)",
            name="ck_applied_rates_frozen_revenue_and_base_together",
        ),
        # The target margin frozen with its source (desk-alerts): both or neither, a flight without a target has none.
        CheckConstraint(
            "(target_margin_pct IS NULL) = (target_margin_source IS NULL)",
            name="ck_applied_rates_target_with_its_source",
        ),
        CheckConstraint(
            "target_margin_source IS NULL OR target_margin_source IN ('line', 'campaign', 'default')",
            name="ck_applied_rates_target_source",
        ),
        CheckConstraint(
            "target_margin_pct IS NULL OR target_margin_pct BETWEEN 0 AND 100",
            name="ck_applied_rates_target_percentage_range",
        ),
        Index(
            "ix_applied_rates_counter", "counter_group_id", "counter_agency_id", "counter_channel_id", "counter_year"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    campaign_line_period_id: Mapped[int] = mapped_column(
        ForeignKey("campaign_line_periods.id"), nullable=False, unique=True
    )
    rebate_schedule_id: Mapped[int | None] = mapped_column(ForeignKey("rebate_schedules.id"), nullable=True)
    ladder_step: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    source_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    agency_exception: Mapped[bool] = mapped_column(Boolean, nullable=False)
    zero_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    effective_rate: Mapped[Decimal] = mapped_column(_RATE, nullable=False)
    counter_group_id: Mapped[int] = mapped_column(ForeignKey("holding_groups.id"), nullable=False)
    counter_agency_id: Mapped[int | None] = mapped_column(ForeignKey("agencies.id"), nullable=True)
    counter_channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id"), nullable=False)
    counter_year: Mapped[int] = mapped_column(Integer, nullable=False)
    position_before: Mapped[Decimal] = mapped_column(_AMOUNT, nullable=False)
    position_after: Mapped[Decimal] = mapped_column(_AMOUNT, nullable=False)
    rebate_amount: Mapped[Decimal] = mapped_column(_AMOUNT, nullable=False)
    platform_rate: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    # Only for a target flight: the revenue its DSP reported and the gross its rebate was priced on, as of closing, so
    # that a later restatement does not move a closed month. Both null for a committed flight, whose sale is the contract.
    revenue_amount: Mapped[Decimal | None] = mapped_column(_AMOUNT, nullable=True)
    rebate_base_amount: Mapped[Decimal | None] = mapped_column(_AMOUNT, nullable=True)
    # The campaign's extra rate in force when the flight was closed, and the rebate exception that priced it. A row
    # written before desk-costs reads an extra rate of zero and no exception, which were its flight's.
    extra_rate: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, server_default=text("0"))
    campaign_rebate_exception_id: Mapped[int | None] = mapped_column(
        ForeignKey("campaign_rebate_exceptions.id"), nullable=True
    )
    # The target margin the flight was resolved, its source and whether its campaign was a measurement campaign, as of
    # closing (desk-alerts). A row written before desk-alerts holds no target, no source and false.
    target_margin_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    target_margin_source: Mapped[str | None] = mapped_column(String(8), nullable=True)
    measurement_campaign: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    closed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    closed_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)


class MonthClosingRecord(Base):
    """One closing run that froze at least one flight of a month. Added once, never changed or deleted.

    A month is closed when it holds one; it holds more when a flight registered in it after its closing is frozen by
    a later closing.
    """

    __tablename__ = "month_closings"
    __table_args__ = (
        CheckConstraint("period_month BETWEEN 1 AND 12", name="ck_month_closings_period_month"),
        Index("ix_month_closings_period", "period_year", "period_month"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    period_year: Mapped[int] = mapped_column(Integer, nullable=False)
    period_month: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    closed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    closed_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    # The last day the closing counted (D-1 of the day it ran).
    as_of: Mapped[date] = mapped_column(Date, nullable=False)


class MonthClosingBatchRecord(Base):
    """The latest succeeded ingestion batch of one DSP when a closing ran: the delivery its flights were frozen with."""

    __tablename__ = "month_closing_batches"

    month_closing_id: Mapped[int] = mapped_column(ForeignKey("month_closings.id"), primary_key=True)
    dsp_id: Mapped[int] = mapped_column(ForeignKey("dsps.id"), primary_key=True)
    ingestion_batch_id: Mapped[int] = mapped_column(ForeignKey("ingestion_batches.id"), nullable=False)


# Amounts frozen as the margin reports them, rounded to the cent; the window sums keep the precision of the delivery.
_ROUNDED = Numeric(18, 2)
_WINDOW_SUM = Numeric(18, 6)


class ClosedFlightSnapshotRecord(Base):
    """Every figure a closed flight reports and the delivery it was computed on. Added once, never changed or deleted.

    A closed flight is read only from here; the delivery stored afterwards only feeds the warning that it changed.
    """

    __tablename__ = "closed_flight_snapshots"
    __table_args__ = (
        CheckConstraint(
            "(volume_commitment = 'target') = (gross_revenue IS NOT NULL)",
            name="ck_closed_flight_snapshots_gross_with_target",
        ),
        CheckConstraint(
            "delivery_metric IN ('impressions', 'ots')", name="ck_closed_flight_snapshots_delivery_metric"
        ),
        CheckConstraint(
            "volume_commitment IN ('committed', 'target')", name="ck_closed_flight_snapshots_volume_commitment"
        ),
        # The billing a closing froze (committed-billing-and-review). A snapshot written before it has none of the
        # basis, the carry-over and its flag: the three are null together, and its flight keeps the revenue it had.
        CheckConstraint(
            "(billing_basis IS NULL) = (carryover IS NULL) AND (billing_basis IS NULL) = (carryover_billable IS NULL)"
            " AND (billing_basis IS NOT NULL OR (billable IS NULL AND billing_adjustment_id IS NULL))",
            name="ck_closed_flight_snapshots_billing_together",
        ),
        CheckConstraint(
            "billing_basis IS NULL OR billing_basis IN ('minimum', 'delivered', 'contracted', 'custom', 'reported')",
            name="ck_closed_flight_snapshots_billing_basis",
        ),
        CheckConstraint(
            "billing_basis IS NULL OR (billing_basis = 'reported') = (volume_commitment = 'target')",
            name="ck_closed_flight_snapshots_reported_with_target",
        ),
        CheckConstraint(
            "(billing_basis IN ('minimum', 'delivered', 'contracted')) = (billable IS NOT NULL)",
            name="ck_closed_flight_snapshots_billable_with_volume_basis",
        ),
        CheckConstraint(
            "billing_basis NOT IN ('delivered', 'contracted', 'custom') OR billing_adjustment_id IS NOT NULL",
            name="ck_closed_flight_snapshots_adjustment_with_adjusted_basis",
        ),
        CheckConstraint("carryover IS NULL OR carryover >= 0", name="ck_closed_flight_snapshots_carryover_not_negative"),
        # The costs a closing froze (desk-costs): never negative, and a part of a fixed cost names its row.
        CheckConstraint(
            "extra_cost >= 0 AND fixed_cost >= 0", name="ck_closed_flight_snapshots_costs_not_negative"
        ),
        CheckConstraint(
            "fixed_cost = 0 OR campaign_fixed_cost_id IS NOT NULL",
            name="ck_closed_flight_snapshots_fixed_cost_with_its_row",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    applied_rate_id: Mapped[int] = mapped_column(ForeignKey("applied_rates.id"), nullable=False, unique=True)
    month_closing_id: Mapped[int] = mapped_column(ForeignKey("month_closings.id"), nullable=False, index=True)
    revenue: Mapped[Decimal] = mapped_column(_ROUNDED, nullable=False)
    contracted_revenue: Mapped[Decimal] = mapped_column(_ROUNDED, nullable=False)
    media_cost: Mapped[Decimal] = mapped_column(_ROUNDED, nullable=False)
    rebate: Mapped[Decimal] = mapped_column(_ROUNDED, nullable=False)
    platform_cost: Mapped[Decimal] = mapped_column(_ROUNDED, nullable=False)
    margin: Mapped[Decimal] = mapped_column(_ROUNDED, nullable=False)
    # Only a target flight has a gross: the check above ties it to the commitment.
    gross_revenue: Mapped[Decimal | None] = mapped_column(_ROUNDED, nullable=True)
    delivered_impressions: Mapped[int] = mapped_column(BigInteger, nullable=False)
    delivered: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    window_media_cost: Mapped[Decimal] = mapped_column(_WINDOW_SUM, nullable=False)
    window_reported_revenue: Mapped[Decimal] = mapped_column(_WINDOW_SUM, nullable=False)
    window_buyer_spend: Mapped[Decimal] = mapped_column(_WINDOW_SUM, nullable=False)
    window_data_cost: Mapped[Decimal] = mapped_column(_WINDOW_SUM, nullable=False)
    gross_differs_from_buyer_spend: Mapped[bool] = mapped_column(Boolean, nullable=False)
    data_cost_reported: Mapped[bool] = mapped_column(Boolean, nullable=False)
    delivery_metric: Mapped[str] = mapped_column(String, nullable=False)
    sale_cpm: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    contracted_impressions: Mapped[int] = mapped_column(BigInteger, nullable=False)
    volume_commitment: Mapped[str] = mapped_column(String, nullable=False)
    # How the billing was reached, the volume it was billed on (none for a custom amount or a target flight), the
    # carry-over the flight had received and whether it was billable, and the adjustment in force, if any.
    billing_basis: Mapped[str | None] = mapped_column(String(16), nullable=True)
    billable: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    carryover: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    carryover_billable: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    billing_adjustment_id: Mapped[int | None] = mapped_column(
        ForeignKey("flight_billing_adjustments.id"), nullable=True
    )
    # The extra cost, the flight's part of the fixed cost of its campaign month and the row it was split from. A snapshot
    # written before desk-costs reads zero for both and no row, which were the costs of its flight.
    extra_cost: Mapped[Decimal] = mapped_column(_ROUNDED, nullable=False, server_default=text("0"))
    fixed_cost: Mapped[Decimal] = mapped_column(_ROUNDED, nullable=False, server_default=text("0"))
    campaign_fixed_cost_id: Mapped[int | None] = mapped_column(ForeignKey("campaign_fixed_costs.id"), nullable=True)


class FlightBillingAdjustmentRecord(Base):
    """A manual adjustment of a committed flight's billing. Rows are only added; the latest of a flight is in force.

    The first three bases are recomputed from the delivery until the month is closed; `custom` carries its amount.
    """

    __tablename__ = "flight_billing_adjustments"
    __table_args__ = (
        CheckConstraint(
            "basis IN ('minimum', 'delivered', 'contracted', 'custom')", name="ck_flight_billing_adjustments_basis"
        ),
        CheckConstraint(
            "(basis = 'custom') = (amount IS NOT NULL)", name="ck_flight_billing_adjustments_amount_with_custom"
        ),
        CheckConstraint("amount IS NULL OR amount >= 0", name="ck_flight_billing_adjustments_amount_not_negative"),
        CheckConstraint("length(btrim(reason)) > 0", name="ck_flight_billing_adjustments_reason_not_blank"),
        Index("ix_flight_billing_adjustments_flight", "campaign_line_period_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    campaign_line_period_id: Mapped[int] = mapped_column(ForeignKey("campaign_line_periods.id"), nullable=False)
    basis: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[Decimal | None] = mapped_column(_ROUNDED, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())


class CampaignPeriodReviewRecord(Base):
    """A review event of a campaign in a month: a review, or a reopening that returns it to pending review.

    Added once, never changed or deleted. The state of the campaign is derived from the latest event and from its flights
    (finance/monthly-review); an edit of a flight that reopens a review names the flight it changed, and an edit of a
    cost of the campaign (a fixed cost, an extra cost, a rebate exception) names none.
    """

    __tablename__ = "campaign_period_reviews"
    __table_args__ = (
        CheckConstraint("kind IN ('reviewed', 'reopened')", name="ck_campaign_period_reviews_kind"),
        CheckConstraint(
            "cause IS NULL OR cause IN ('withdrawn', 'adjustment', 'carryover', 'carryover_billable', 'fixed_cost',"
            " 'extra_cost', 'rebate_exception')",
            name="ck_campaign_period_reviews_cause",
        ),
        CheckConstraint("(kind = 'reviewed') = (cause IS NULL)", name="ck_campaign_period_reviews_cause_with_reopening"),
        CheckConstraint(
            "COALESCE(cause IN ('adjustment', 'carryover', 'carryover_billable'), false) = (campaign_line_period_id IS NOT NULL)",
            name="ck_campaign_period_reviews_flight_with_edit",
        ),
        Index("ix_campaign_period_reviews_period", "campaign_period_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    campaign_period_id: Mapped[int] = mapped_column(ForeignKey("campaign_periods.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    cause: Mapped[str | None] = mapped_column(String(24), nullable=True)
    campaign_line_period_id: Mapped[int | None] = mapped_column(ForeignKey("campaign_line_periods.id"), nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())


class AppliedRateBracketRecord(Base):
    """The part of a frozen flight's revenue that fell in one bracket. Added once, never changed or deleted."""

    __tablename__ = "applied_rate_brackets"
    __table_args__ = (
        UniqueConstraint("applied_rate_id", "position", name="uq_applied_rate_brackets_rate_position"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    applied_rate_id: Mapped[int] = mapped_column(ForeignKey("applied_rates.id"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    lower: Mapped[Decimal] = mapped_column(_AMOUNT, nullable=False)
    upper: Mapped[Decimal | None] = mapped_column(_AMOUNT, nullable=True)
    rate: Mapped[Decimal] = mapped_column(_RATE, nullable=False)
    amount: Mapped[Decimal] = mapped_column(_AMOUNT, nullable=False)
    rebate: Mapped[Decimal] = mapped_column(_AMOUNT, nullable=False)


class CampaignFixedCostRecord(Base):
    """The fixed cost of a campaign month, in euros, with its concept. Rows are only added; the latest of a campaign month
    is in force, and an amount of zero removes it (finance/campaign-costs)."""

    __tablename__ = "campaign_fixed_costs"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="ck_campaign_fixed_costs_amount_not_negative"),
        CheckConstraint("length(btrim(concept)) > 0", name="ck_campaign_fixed_costs_concept_not_blank"),
        Index("ix_campaign_fixed_costs_period", "campaign_period_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    campaign_period_id: Mapped[int] = mapped_column(ForeignKey("campaign_periods.id"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(_ROUNDED, nullable=False)
    concept: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())


class CampaignExtraCostRecord(Base):
    """The extra cost of a campaign in euros per thousand delivered impressions, with its concept. Rows are only added;
    the latest of a campaign is in force, and a rate of zero removes it (finance/campaign-costs)."""

    __tablename__ = "campaign_extra_costs"
    __table_args__ = (
        CheckConstraint("rate_per_thousand >= 0", name="ck_campaign_extra_costs_rate_not_negative"),
        CheckConstraint("length(btrim(concept)) > 0", name="ck_campaign_extra_costs_concept_not_blank"),
        Index("ix_campaign_extra_costs_campaign", "campaign_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), nullable=False)
    # The precision of the platform rate.
    rate_per_thousand: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    concept: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())


class CampaignRebateExceptionRecord(Base):
    """The rebate exception of a campaign, with its reason. Rows are only added; the latest of a campaign is in force,
    and the `schedule` mode returns the campaign to its scale (finance/rebate-exception).

    `rate` is a fixed rate's only, and `counts_towards_counter` says whether the campaign's billing adds to its counter,
    for every mode but `schedule`.
    """

    __tablename__ = "campaign_rebate_exceptions"
    __table_args__ = (
        CheckConstraint(
            "mode IN ('schedule', 'none', 'fixed_rate')", name="ck_campaign_rebate_exceptions_mode"
        ),
        CheckConstraint(
            "(mode = 'fixed_rate') = (rate IS NOT NULL)", name="ck_campaign_rebate_exceptions_rate_with_fixed_rate"
        ),
        CheckConstraint("rate IS NULL OR rate BETWEEN 0 AND 1", name="ck_campaign_rebate_exceptions_rate_range"),
        CheckConstraint(
            "(mode = 'schedule') = (counts_towards_counter IS NULL)",
            name="ck_campaign_rebate_exceptions_flag_without_schedule",
        ),
        CheckConstraint("length(btrim(reason)) > 0", name="ck_campaign_rebate_exceptions_reason_not_blank"),
        Index("ix_campaign_rebate_exceptions_campaign", "campaign_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 6), nullable=True)
    counts_towards_counter: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
