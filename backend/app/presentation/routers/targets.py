"""The values the control desk's warnings are computed from (desk-alerts): the target margins and the quality
thresholds at the default, campaign and line levels, and the measurement flag of a campaign.

Operations records them and, with finance, reads them. Each value is only added with its author and its moment; none
takes a month lock or reopens a review, since no value moves an amount.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, status

from app.application.services.alert_settings_service import AlertSettingsService
from app.application.services.author_names import AuthorNames
from app.domain.models.user import RoleName, User
from app.domain.value_objects.alert_settings import ChannelFamily, FormatKind, QualityMetric
from app.presentation.dependencies.auth import require_roles
from app.presentation.dependencies.providers import get_alert_settings_service, get_author_names
from app.presentation.schemas.targets import (
    CampaignTargetMarginRequest,
    CampaignTargetMarginResponse,
    CampaignThresholdRequest,
    CampaignThresholdResponse,
    CampaignValuesResponse,
    DefaultsResponse,
    DefaultTargetMarginRequest,
    DefaultTargetMarginResponse,
    DefaultThresholdRequest,
    DefaultThresholdResponse,
    MeasurementRequest,
    MeasurementResponse,
    campaign_authors,
    campaign_values_response,
    defaults_authors,
    defaults_response,
)

router = APIRouter(prefix="/targets", tags=["targets"])

Service = Annotated[AlertSettingsService, Depends(get_alert_settings_service)]
Names = Annotated[AuthorNames, Depends(get_author_names)]
CampaignId = Annotated[int, Path(ge=1)]


@router.get("/defaults", response_model=DefaultsResponse)
def get_defaults(
    _user: Annotated[User, Depends(require_roles(RoleName.OPERATIONS, RoleName.FINANCE))],
    service: Service,
    names: Names,
) -> DefaultsResponse:
    """The default target margin of each channel family and the default threshold of each format kind and metric,
    each with its history, latest first. Writes nothing. Requires: operations or finance role."""
    defaults = service.defaults()
    return defaults_response(defaults, names.of(defaults_authors(defaults)))


@router.post("/defaults/target-margins", response_model=DefaultTargetMarginResponse, status_code=status.HTTP_201_CREATED)
def record_default_target_margin(
    body: DefaultTargetMarginRequest,
    user: Annotated[User, Depends(require_roles(RoleName.OPERATIONS))],
    service: Service,
    names: Names,
) -> DefaultTargetMarginResponse:
    """Record the default target margin of a channel family; the latest is the one in force. Requires: operations
    role."""
    entry = service.record_default_target_margin(ChannelFamily(body.channel_family), body.target_margin_pct, user.id)
    return DefaultTargetMarginResponse.from_entry(entry, names.of([entry.created_by]))


@router.post("/defaults/quality-thresholds", response_model=DefaultThresholdResponse, status_code=status.HTTP_201_CREATED)
def record_default_quality_threshold(
    body: DefaultThresholdRequest,
    user: Annotated[User, Depends(require_roles(RoleName.OPERATIONS))],
    service: Service,
    names: Names,
) -> DefaultThresholdResponse:
    """Record the default threshold of a format kind and metric; the latest is the one in force. Requires: operations
    role."""
    entry = service.record_default_threshold(
        FormatKind(body.format_kind), QualityMetric(body.metric), body.threshold_pct, user.id
    )
    return DefaultThresholdResponse.from_entry(entry, names.of([entry.created_by]))


@router.get("/campaigns/{campaign_id}", response_model=CampaignValuesResponse)
def get_campaign_values(
    campaign_id: CampaignId,
    _user: Annotated[User, Depends(require_roles(RoleName.OPERATIONS, RoleName.FINANCE))],
    service: Service,
    names: Names,
) -> CampaignValuesResponse:
    """The target margin, the thresholds and the measurement flag of a campaign and of each of its lines, with their
    history and, for a line, the resolved values. Writes nothing. Requires: operations or finance role."""
    values = service.campaign(campaign_id)
    return campaign_values_response(values, names.of(campaign_authors(values)))


@router.post(
    "/campaigns/{campaign_id}/target-margins", response_model=CampaignTargetMarginResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_campaign_target_margin(
    campaign_id: CampaignId,
    body: CampaignTargetMarginRequest,
    user: Annotated[User, Depends(require_roles(RoleName.OPERATIONS))],
    service: Service,
    names: Names,
) -> CampaignTargetMarginResponse:
    """Record the target margin of a campaign or of one of its lines; the latest of each is the one in force. Requires:
    operations role."""
    entry = service.record_target_margin(campaign_id, body.campaign_line_id, body.target_margin_pct, user.id)
    return CampaignTargetMarginResponse.from_entry(entry, campaign_id, names.of([entry.created_by]))


@router.post(
    "/campaigns/{campaign_id}/quality-thresholds", response_model=CampaignThresholdResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_campaign_quality_threshold(
    campaign_id: CampaignId,
    body: CampaignThresholdRequest,
    user: Annotated[User, Depends(require_roles(RoleName.OPERATIONS))],
    service: Service,
    names: Names,
) -> CampaignThresholdResponse:
    """Record a threshold of a campaign or of one of its lines; the latest of each key is the one in force. Requires:
    operations role."""
    entry = service.record_threshold(
        campaign_id, body.campaign_line_id, None if body.format_kind is None else FormatKind(body.format_kind),
        QualityMetric(body.metric), body.threshold_pct, user.id,
    )
    return CampaignThresholdResponse.from_entry(entry, campaign_id, names.of([entry.created_by]))


@router.post(
    "/campaigns/{campaign_id}/measurement", response_model=MeasurementResponse, status_code=status.HTTP_201_CREATED
)
def record_measurement_flag(
    campaign_id: CampaignId,
    body: MeasurementRequest,
    user: Annotated[User, Depends(require_roles(RoleName.OPERATIONS))],
    service: Service,
    names: Names,
) -> MeasurementResponse:
    """Record whether a campaign is a measurement campaign; the latest is the one in force. Requires: operations
    role."""
    entry = service.record_measurement(campaign_id, body.measurement, user.id)
    return MeasurementResponse.from_entry(entry, names.of([entry.created_by]))
