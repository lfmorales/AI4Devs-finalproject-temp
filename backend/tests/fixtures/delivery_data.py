"""Builders for persisted campaign lines and ingestion batches that delivery rows can reference.

These create their own master rows instead of calling seed_master_data: that helper restarts
identity sequences, which collides with rows other infrastructure tests commit for real.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.infrastructure.persistence.models.campaign import (
    CampaignLinePeriodRecord,
    CampaignLineRecord,
    CampaignPeriodRecord,
    CampaignRecord,
)
from app.infrastructure.persistence.models.delivery import IngestionBatchRecord
from app.infrastructure.persistence.models.dsp_mapping import DSPMappingRecord
from app.infrastructure.persistence.models.masters import (
    AdvertiserRecord,
    AgencyRecord,
    CampaignTypeRecord,
    ChannelRecord,
    DSPRecord,
    FormatRecord,
    HoldingGroupRecord,
    SalesRepRecord,
    SectorRecord,
)

CONTRACTED_IMPRESSIONS = 1_000_000
_DSP_NAME = "Delivery fixture DSP"


def seeded_dsp_id(session: Session) -> int:
    """Return the id of the fixture DSP, creating it on first use within the session."""
    dsp = session.scalars(select(DSPRecord).where(DSPRecord.name == _DSP_NAME)).first()
    if dsp is None:
        dsp = DSPRecord(name=_DSP_NAME, is_active=True)
        session.add(dsp)
        session.flush()
    return dsp.id


def insert_campaign_line(
    session: Session,
    campaign_name: str = "Delivery fixture campaign",
    start_date: date = date(2026, 8, 1),
    end_date: date = date(2026, 8, 31),
    status: str = "active",
    dsp_id: int | None = None,
    line_start: date | None = None,
    line_end: date | None = None,
    delivery_metric: str = "impressions",
) -> int:
    """Persist a campaign with one period, one numbered line under it and the line's flight; return the line id.

    The line's channel counts delivery in `delivery_metric` (impressions or ots).

    The line runs over the campaign's dates unless line_start / line_end narrow it. The period and the
    flight cover the line, so rules that read a flight window see the same days as the line.
    """
    holding_group = HoldingGroupRecord(name=f"{campaign_name} group")
    advertiser = AdvertiserRecord(name=f"{campaign_name} advertiser")
    campaign_type = CampaignTypeRecord(name=f"{campaign_name} type")
    sector = SectorRecord(name=f"{campaign_name} sector")
    sales_rep = SalesRepRecord(name=f"{campaign_name} rep")
    channel = ChannelRecord(name=f"{campaign_name} channel", delivery_metric=delivery_metric)
    line_format = FormatRecord(name=f"{campaign_name} format")
    session.add_all([holding_group, advertiser, campaign_type, sector, sales_rep, channel, line_format])
    session.flush()
    agency = AgencyRecord(holding_group_id=holding_group.id, name=f"{campaign_name} agency")
    session.add(agency)
    session.flush()

    campaign = CampaignRecord(
        name=campaign_name,
        display_name=campaign_name,
        agency_id=agency.id,
        advertiser_id=advertiser.id,
        campaign_type_id=campaign_type.id,
        sector_id=sector.id,
        sales_rep_id=sales_rep.id,
        start_date=start_date,
        end_date=end_date,
        status=status,
    )
    session.add(campaign)
    session.flush()
    period = CampaignPeriodRecord(
        campaign_id=campaign.id,
        period_year=2026,
        period_month=8,
        period_start=start_date,
        period_end=end_date,
    )
    session.add(period)
    session.flush()
    line = CampaignLineRecord(
        campaign_id=campaign.id,
        line_number=1,
        start_date=line_start or start_date,
        end_date=line_end or end_date,
        dsp_id=dsp_id if dsp_id is not None else seeded_dsp_id(session),
        channel_id=channel.id,
        format_id=line_format.id,
        scope="national",
        market_description="Nacional",
        contracted_impressions=CONTRACTED_IMPRESSIONS,
        sale_cpm=Decimal("5.00"),
    )
    session.add(line)
    session.flush()
    session.add(CampaignLinePeriodRecord(
        campaign_line_id=line.id,
        campaign_period_id=period.id,
        flight_start=line.start_date,
        flight_end=line.end_date,
        contracted_impressions=CONTRACTED_IMPRESSIONS,
    ))
    session.flush()
    return line.id


def replace_flights(session: Session, campaign_line_id: int, windows: list[tuple[date, date]]) -> list[int]:
    """Give a line exactly these flights, one per window, each in a period of its own month; return the period ids.

    A window must sit inside one calendar month. As the registration does, a campaign has one period per month: a
    window reuses the campaign's period of its month, and a period of the campaign left without any flight is removed.
    Only a second window of the line in the same month gets a period of its own, since a line has one flight per period.
    """
    from sqlalchemy import delete

    session.execute(delete(CampaignLinePeriodRecord).where(CampaignLinePeriodRecord.campaign_line_id == campaign_line_id))
    campaign_id = campaign_id_of(session, campaign_line_id)
    session.execute(delete(CampaignPeriodRecord).where(
        CampaignPeriodRecord.campaign_id == campaign_id,
        ~exists().where(CampaignLinePeriodRecord.campaign_period_id == CampaignPeriodRecord.id),
    ))
    period_ids: list[int] = []
    for flight_start, flight_end in windows:
        period = session.scalars(
            select(CampaignPeriodRecord).where(
                CampaignPeriodRecord.campaign_id == campaign_id,
                CampaignPeriodRecord.period_year == flight_start.year,
                CampaignPeriodRecord.period_month == flight_start.month,
                CampaignPeriodRecord.id.not_in(period_ids),
            ).order_by(CampaignPeriodRecord.id)
        ).first()
        if period is None:
            period = CampaignPeriodRecord(
                campaign_id=campaign_id, period_year=flight_start.year, period_month=flight_start.month,
                period_start=flight_start, period_end=flight_end,
            )
            session.add(period)
            session.flush()
        session.add(CampaignLinePeriodRecord(
            campaign_line_id=campaign_line_id, campaign_period_id=period.id,
            flight_start=flight_start, flight_end=flight_end, contracted_impressions=CONTRACTED_IMPRESSIONS,
        ))
        period_ids.append(period.id)
    session.flush()
    return period_ids


def add_line_to_campaign(session: Session, existing_line_id: int, line_number: int) -> int:
    """Add another line to the campaign of an existing one: same dates, DSP, channel and format, one flight.

    The flight reuses the existing line's period, so both lines run the same window under the same campaign.
    """
    existing = session.get(CampaignLineRecord, existing_line_id)
    assert existing is not None
    flight = session.scalars(
        select(CampaignLinePeriodRecord).where(CampaignLinePeriodRecord.campaign_line_id == existing_line_id)
    ).first()
    assert flight is not None
    line = CampaignLineRecord(
        campaign_id=existing.campaign_id, line_number=line_number, start_date=existing.start_date,
        end_date=existing.end_date, dsp_id=existing.dsp_id, channel_id=existing.channel_id,
        format_id=existing.format_id, scope="national", market_description="Nacional",
        contracted_impressions=CONTRACTED_IMPRESSIONS, sale_cpm=Decimal("5.00"),
    )
    session.add(line)
    session.flush()
    session.add(CampaignLinePeriodRecord(
        campaign_line_id=line.id, campaign_period_id=flight.campaign_period_id,
        flight_start=flight.flight_start, flight_end=flight.flight_end, contracted_impressions=CONTRACTED_IMPRESSIONS,
    ))
    session.flush()
    return line.id


def period_of_line(session: Session, campaign_line_id: int) -> int:
    """The campaign period of a fixture line's only flight."""
    return session.scalars(
        select(CampaignLinePeriodRecord.campaign_period_id)
        .where(CampaignLinePeriodRecord.campaign_line_id == campaign_line_id)
    ).one()


def insert_ingestion_batch(session: Session, route: str = "api") -> int:
    """Persist a finished ingestion batch for the fixture DSP and return its id."""
    batch = IngestionBatchRecord(
        dsp_id=seeded_dsp_id(session),
        route=route,
        source_file=None,
        started_at=datetime(2026, 8, 4, 2, 0),
        finished_at=datetime(2026, 8, 4, 2, 5),
        status="succeeded",
        row_count=0,
    )
    session.add(batch)
    session.flush()
    return batch.id


def insert_other_dsp(session: Session, name: str = "Another fixture DSP") -> int:
    dsp = DSPRecord(name=name, is_active=True)
    session.add(dsp)
    session.flush()
    return dsp.id


def insert_mapping(
    session: Session,
    campaign_line_id: int,
    dsp_id: int,
    external_campaign_id: str = "1001",
    external_line_item_id: str = "2001",
    validated_at: datetime | None = datetime(2026, 8, 1, 9, 0),
) -> None:
    session.add(DSPMappingRecord(
        campaign_line_id=campaign_line_id,
        dsp_id=dsp_id,
        external_campaign_id=external_campaign_id,
        external_line_item_id=external_line_item_id,
        validated_at=validated_at,
    ))
    session.flush()


def campaign_id_of(session: Session, campaign_line_id: int) -> int:
    return session.scalars(select(CampaignLineRecord.campaign_id).where(CampaignLineRecord.id == campaign_line_id)).one()


def insert_user(session: Session, email: str = "resolver@example.com") -> int:
    from app.infrastructure.persistence.models.identity import UserRecord

    user = UserRecord(email=email, full_name="Resolver", is_active=True)
    session.add(user)
    session.flush()
    return user.id


def insert_delivery(
    session: Session,
    campaign_line_id: int,
    delivery_day: date,
    impressions: int,
    batch_id: int,
    media_cost: Decimal = Decimal("0"),
    ots: Decimal = Decimal(0),
    buyer_spend: Decimal = Decimal(0),
    reported_revenue: Decimal = Decimal(0),
    third_party_data_cost: Decimal = Decimal(0),
    audience_data_cost: Decimal = Decimal(0),
    clicks: int = 0,
    measurable_impressions: int = 0,
    viewable_impressions: int = 0,
    video_completions: int = 0,
) -> None:
    from app.infrastructure.persistence.models.delivery import DailyDeliveryRecord

    session.add(DailyDeliveryRecord(
        campaign_line_id=campaign_line_id, ingestion_batch_id=batch_id, delivery_date=delivery_day,
        impressions=impressions, clicks=clicks, media_cost=media_cost, measurable_impressions=measurable_impressions,
        viewable_impressions=viewable_impressions, video_completions=video_completions, ots=ots,
        buyer_spend=buyer_spend, reported_revenue=reported_revenue, third_party_data_cost=third_party_data_cost,
        audience_data_cost=audience_data_cost,
    ))
    session.flush()


def put_line_on_channel(session: Session, campaign_line_id: int, channel_name: str) -> None:
    """Move a line to the channel of that name, created when it does not exist yet."""
    from sqlalchemy import select, text

    from app.infrastructure.persistence.models.campaign import CampaignLineRecord
    from app.infrastructure.persistence.models.masters import ChannelRecord

    line = session.get(CampaignLineRecord, campaign_line_id)
    assert line is not None
    session.execute(text("INSERT INTO channels (name) VALUES (:name) ON CONFLICT DO NOTHING"), {"name": channel_name})
    line.channel_id = session.scalars(select(ChannelRecord.id).where(ChannelRecord.name == channel_name)).one()
    session.flush()
