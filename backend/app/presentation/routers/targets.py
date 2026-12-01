"""The values the control desk's warnings are computed from (desk-alerts): the target margins and the quality
thresholds at the default, campaign and line levels, and the measurement flag of a campaign.

Each route declares its roles ahead of its behaviour, so that the access matrix holds from the start; until its task
is implemented, a route answers 501 with a code and a message and no value.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.domain.models.user import RoleName, User
from app.presentation.dependencies.auth import require_roles

router = APIRouter(prefix="/targets", tags=["targets"])


def _not_implemented() -> JSONResponse:
    """The body of a route whose behaviour is not implemented yet: a code and a message, never a value."""
    return JSONResponse(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        content={"code": "not_implemented", "message": "This route is declared but not implemented yet."},
    )


@router.get("/defaults")
def get_defaults(
    _user: Annotated[User, Depends(require_roles(RoleName.OPERATIONS, RoleName.FINANCE))],
) -> JSONResponse:
    """The default target margin of each channel family and the default threshold of each format kind and metric,
    each with its history. Writes nothing. Requires: operations or finance role."""
    return _not_implemented()


@router.post("/defaults/target-margins")
def record_default_target_margin(
    _user: Annotated[User, Depends(require_roles(RoleName.OPERATIONS))],
) -> JSONResponse:
    """Record the default target margin of a channel family; the latest is the one in force. Requires: operations
    role."""
    return _not_implemented()


@router.post("/defaults/quality-thresholds")
def record_default_quality_threshold(
    _user: Annotated[User, Depends(require_roles(RoleName.OPERATIONS))],
) -> JSONResponse:
    """Record the default threshold of a format kind and metric; the latest is the one in force. Requires: operations
    role."""
    return _not_implemented()


@router.get("/campaigns/{campaign_id}")
def get_campaign_values(
    campaign_id: int,
    _user: Annotated[User, Depends(require_roles(RoleName.OPERATIONS, RoleName.FINANCE))],
) -> JSONResponse:
    """The target margin, the thresholds and the measurement flag of a campaign and of each of its lines, with their
    history and, for a line, the resolved values. Writes nothing. Requires: operations or finance role."""
    return _not_implemented()


@router.post("/campaigns/{campaign_id}/target-margins")
def record_campaign_target_margin(
    campaign_id: int,
    _user: Annotated[User, Depends(require_roles(RoleName.OPERATIONS))],
) -> JSONResponse:
    """Record the target margin of a campaign or of one of its lines; the latest of each is the one in force.
    Requires: operations role."""
    return _not_implemented()


@router.post("/campaigns/{campaign_id}/quality-thresholds")
def record_campaign_quality_threshold(
    campaign_id: int,
    _user: Annotated[User, Depends(require_roles(RoleName.OPERATIONS))],
) -> JSONResponse:
    """Record a threshold of a campaign or of one of its lines; the latest of each key is the one in force.
    Requires: operations role."""
    return _not_implemented()


@router.post("/campaigns/{campaign_id}/measurement")
def record_measurement_flag(
    campaign_id: int,
    _user: Annotated[User, Depends(require_roles(RoleName.OPERATIONS))],
) -> JSONResponse:
    """Record whether a campaign is a measurement campaign; the latest is the one in force. Requires: operations
    role."""
    return _not_implemented()
