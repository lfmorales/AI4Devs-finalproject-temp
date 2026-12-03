"""Composition root: the one place where presentation wires infrastructure to interfaces.

Tests replace get_authentication_service through app.dependency_overrides,
so no other module needs to know which implementations are in use.
"""

from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from functools import lru_cache
from typing import Annotated

import httpx
from fastapi import Depends
from sqlalchemy.orm import Session, sessionmaker

from app.application.services.authentication_service import AuthenticationService
from app.application.services.campaign_line_service import CampaignLineService
from app.application.services.campaign_status_service import CampaignStatusService
from app.application.services.dsp_catalog_service import DspCatalogService
from app.application.services.dsp_mapping_service import DspMappingService
from app.application.services.exception_linking_service import ExceptionLinkingService
from app.application.services.ingestion_exception_service import IngestionExceptionService
from app.application.services.line_mapping_removal_service import LineMappingRemovalService
from app.application.services.alert_settings_service import AlertSettingsService
from app.application.services.author_names import AuthorNames
from app.application.services.billing_adjustment_service import BillingAdjustmentService
from app.application.services.campaign_cost_service import CampaignCostService
from app.application.services.billing_export_service import BillingExportService
from app.application.services.billing_query_service import BillingQueryService
from app.application.services.carryover_service import CarryoverService
from app.application.services.margin_closing_service import MarginClosingService
from app.application.services.margin_masters_service import MarginMastersService
from app.application.services.margin_query_service import MarginQueryService
from app.application.services.monthly_review_service import MonthlyReviewService
from app.application.services.user_activation_service import UserActivationService
from app.config import get_settings
from app.domain.exceptions import DspNotConfiguredError
from app.domain.services.local_calendar import local_today, utc_now
from app.domain.services.dsp_delivery_client import DspDeliveryClient
from app.infrastructure.auth.composite_token_verifier import CompositeTokenVerifier
from app.config import TokenIssuer
from app.infrastructure.auth.issuer_token_verifier import IssuerTokenVerifier
from app.infrastructure.auth.jwks_key_provider import CachedJwksKeyProvider
from app.infrastructure.auth.static_key_provider import InvalidPublicKeyFileError, PemPublicKeyProvider
from app.infrastructure.dsp.adform_delivery_client import AdformDeliveryClient
from app.infrastructure.persistence.database import build_engine, build_session_factory
from app.infrastructure.persistence.repositories.sqlalchemy_alert_settings_repository import (
    SqlAlchemyAlertSettingsRepository,
    SqlAlchemyAlertSettingsTransaction,
)
from app.infrastructure.persistence.repositories.sqlalchemy_campaign_line_query_repository import (
    SqlAlchemyCampaignLineQueryRepository,
)
from app.infrastructure.persistence.repositories.sqlalchemy_campaign_status_repository import (
    SqlAlchemyCampaignStatusRepository,
)
from app.infrastructure.persistence.repositories.sqlalchemy_dsp_catalog_query_repository import (
    SqlAlchemyDspCatalogQueryRepository,
)
from app.infrastructure.persistence.repositories.sqlalchemy_exception_link_repository import (
    SqlAlchemyExceptionLinkRepository,
)
from app.infrastructure.persistence.repositories.sqlalchemy_exception_queue_repository import (
    SqlAlchemyExceptionQueueRepository,
)
from app.infrastructure.persistence.repositories.sqlalchemy_dsp_mapping_repository import (
    SqlAlchemyDspMappingRepository,
)
from app.infrastructure.persistence.repositories.sqlalchemy_line_mapping_removal_repository import (
    SqlAlchemyLineMappingRemovalRepository,
)
from app.infrastructure.persistence.repositories.sqlalchemy_user_name_repository import SqlAlchemyUserNameRepository
from app.infrastructure.persistence.repositories.sqlalchemy_billing_export_repository import (
    SqlAlchemyBillingExportRepository,
)
from app.infrastructure.persistence.repositories.sqlalchemy_billing_read_repository import SqlAlchemyBillingReadRepository
from app.infrastructure.persistence.repositories.sqlalchemy_campaign_cost_repository import (
    SqlAlchemyCampaignCostTransaction,
)
from app.infrastructure.persistence.repositories.sqlalchemy_billing_adjustment_repository import (
    SqlAlchemyBillingAdjustmentTransaction,
)
from app.infrastructure.persistence.repositories.sqlalchemy_review_repository import SqlAlchemyMonthlyReviewTransaction
from app.infrastructure.persistence.repositories.sqlalchemy_carryover_repository import SqlAlchemyCarryoverTransaction
from app.infrastructure.persistence.repositories.sqlalchemy_margin_repositories import (
    SqlAlchemyAppliedRateRepository,
    SqlAlchemyMarginClosingTransaction,
    SqlAlchemyMarginMastersTransaction,
    SqlAlchemyMarginReadRepository,
    SqlAlchemyPlatformRateRepository,
    SqlAlchemyRebateScheduleRepository,
)
from app.infrastructure.persistence.repositories.sqlalchemy_user_repository import (
    SqlAlchemyUserRepository,
)


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return build_session_factory(build_engine(get_settings().database_url))


def _issuer_verifier(issuer: TokenIssuer) -> IssuerTokenVerifier:
    """The key address for Entra, cached and reloaded sparingly; the local public key for the test issuer."""
    if issuer.public_key_file is None:
        if issuer.jwks_url is None:
            raise ValueError(f"The issuer {issuer.issuer} has neither a key address nor a key file")
        return IssuerTokenVerifier(issuer, CachedJwksKeyProvider(issuer.jwks_url))
    try:
        key_provider = PemPublicKeyProvider(issuer.public_key_file)
    except InvalidPublicKeyFileError as error:
        raise ValueError(f"TEST_ISSUER_PUBLIC_KEY_FILE cannot be used: {error}") from error
    return IssuerTokenVerifier(issuer, key_provider)


@lru_cache
def _token_verifier() -> CompositeTokenVerifier:
    # One instance per process, so each issuer's JWKS is fetched once and cached, not per request.
    # Built when the application starts (app.main), so a bad configuration stops the backend there.
    return CompositeTokenVerifier({issuer.issuer: _issuer_verifier(issuer) for issuer in get_settings().token_issuers})


def build_startup_configuration() -> None:
    """Builds the settings, the issuer list and the verifiers; raises on any invalid configuration."""
    _token_verifier()


def get_db_session() -> Iterator[Session]:
    with _session_factory()() as session:
        yield session


def get_authentication_service(
    session: Annotated[Session, Depends(get_db_session)],
) -> AuthenticationService:
    return AuthenticationService(
        token_verifier=_token_verifier(),
        user_repository=SqlAlchemyUserRepository(session),
    )


def get_user_activation_service(
    session: Annotated[Session, Depends(get_db_session)],
) -> UserActivationService:
    return UserActivationService(SqlAlchemyUserRepository(session))


@lru_cache
def _dsp_http_client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(30.0))


# The DSPs whose mappings the user validates by writing the identifier: their pairs are never checked with them.
USER_VALIDATED_DSPS = frozenset({"Equativ"})

# A request must not wait minutes for a report: ten polls at three seconds, then the DSP counts as unreachable.
_REQUEST_PATH_MAX_POLL_ATTEMPTS = 10


def get_dsp_client_resolver() -> Callable[[str], DspDeliveryClient | None]:
    """Maps a DSP name to its connector, or None when it has none yet."""
    settings = get_settings()

    def resolve(dsp_name: str) -> DspDeliveryClient | None:
        if dsp_name != "Adform":
            return None
        if not settings.adform_client_id or settings.adform_client_secret is None:
            raise DspNotConfiguredError("Adform credentials are not configured")
        return AdformDeliveryClient(
            client_id=settings.adform_client_id,
            client_secret=settings.adform_client_secret,
            http_client=_dsp_http_client(),
            max_poll_attempts=_REQUEST_PATH_MAX_POLL_ATTEMPTS,
            today=lambda: local_today(settings.app_timezone, _utc_now),
        )

    return resolve


def get_today() -> date:
    """The day the request is made (D) in the configured zone. A dependency so tests can pin it."""
    return local_today(get_settings().app_timezone, _utc_now)


def get_dsp_mapping_service(
    session: Annotated[Session, Depends(get_db_session)],
    resolver: Annotated[Callable[[str], DspDeliveryClient | None], Depends(get_dsp_client_resolver)],
    today: Annotated[date, Depends(get_today)],
) -> DspMappingService:
    return DspMappingService(
        repository=SqlAlchemyDspMappingRepository(session),
        client_for_dsp=resolver,
        clock=lambda: datetime.now(UTC).replace(tzinfo=None),
        catalog=SqlAlchemyDspCatalogQueryRepository(session),
        today=lambda: today,
        user_validated_dsps=USER_VALIDATED_DSPS,
    )


def get_ingestion_exception_service(
    session: Annotated[Session, Depends(get_db_session)],
) -> IngestionExceptionService:
    return IngestionExceptionService(
        queue=SqlAlchemyExceptionQueueRepository(session),
        clock=lambda: datetime.now(UTC).replace(tzinfo=None),
    )


def get_exception_linking_service(
    session: Annotated[Session, Depends(get_db_session)],
    today: Annotated[date, Depends(get_today)],
) -> ExceptionLinkingService:
    return ExceptionLinkingService(
        links=SqlAlchemyExceptionLinkRepository(session),
        queue=SqlAlchemyExceptionQueueRepository(session),
        clock=lambda: datetime.now(UTC).replace(tzinfo=None),
        today=lambda: today,
    )


def get_line_mapping_removal_service(
    session: Annotated[Session, Depends(get_db_session)],
) -> LineMappingRemovalService:
    return LineMappingRemovalService(SqlAlchemyLineMappingRemovalRepository(session))


def get_dsp_catalog_service(session: Annotated[Session, Depends(get_db_session)]) -> DspCatalogService:
    return DspCatalogService(repository=SqlAlchemyDspCatalogQueryRepository(session))


def get_campaign_line_service(session: Annotated[Session, Depends(get_db_session)]) -> CampaignLineService:
    return CampaignLineService(repository=SqlAlchemyCampaignLineQueryRepository(session))


def _utc_now() -> datetime:
    return utc_now()


def get_campaign_status_service(
    session: Annotated[Session, Depends(get_db_session)],
    today: Annotated[date, Depends(get_today)],
) -> CampaignStatusService:
    return CampaignStatusService(
        repository=SqlAlchemyCampaignStatusRepository(session), today=lambda: today,
        alert_settings=SqlAlchemyAlertSettingsRepository(session),
    )


def get_margin_closing_service(
    session: Annotated[Session, Depends(get_db_session)],
    today: Annotated[date, Depends(get_today)],
) -> MarginClosingService:
    return MarginClosingService(
        SqlAlchemyMarginClosingTransaction(session),
        today=lambda: today,
        now=lambda: datetime.now(UTC).replace(tzinfo=None),
    )


def get_billing_adjustment_service(
    session: Annotated[Session, Depends(get_db_session)],
    today: Annotated[date, Depends(get_today)],
) -> BillingAdjustmentService:
    return BillingAdjustmentService(
        SqlAlchemyBillingAdjustmentTransaction(session),
        today=lambda: today,
        now=lambda: datetime.now(UTC).replace(tzinfo=None),
    )


def get_monthly_review_service(
    session: Annotated[Session, Depends(get_db_session)],
    today: Annotated[date, Depends(get_today)],
) -> MonthlyReviewService:
    return MonthlyReviewService(
        SqlAlchemyMonthlyReviewTransaction(session),
        today=lambda: today,
        now=lambda: datetime.now(UTC).replace(tzinfo=None),
    )


def get_carryover_service(
    session: Annotated[Session, Depends(get_db_session)],
    today: Annotated[date, Depends(get_today)],
) -> CarryoverService:
    return CarryoverService(
        SqlAlchemyCarryoverTransaction(session),
        today=lambda: today,
        now=lambda: datetime.now(UTC).replace(tzinfo=None),
    )


def get_margin_query_service(
    session: Annotated[Session, Depends(get_db_session)],
    today: Annotated[date, Depends(get_today)],
) -> MarginQueryService:
    return MarginQueryService(
        flights=SqlAlchemyMarginReadRepository(session),
        schedules=SqlAlchemyRebateScheduleRepository(session),
        platform_rates=SqlAlchemyPlatformRateRepository(session),
        alert_settings=SqlAlchemyAlertSettingsRepository(session),
        applied_rates=SqlAlchemyAppliedRateRepository(session),
        today=lambda: today,
    )


def get_billing_query_service(
    session: Annotated[Session, Depends(get_db_session)],
    today: Annotated[date, Depends(get_today)],
) -> BillingQueryService:
    return BillingQueryService(
        get_margin_query_service(session, today), SqlAlchemyBillingReadRepository(session), today=lambda: today,
    )


def get_author_names(session: Annotated[Session, Depends(get_db_session)]) -> AuthorNames:
    return AuthorNames(SqlAlchemyUserNameRepository(session))


def get_alert_settings_service(session: Annotated[Session, Depends(get_db_session)]) -> AlertSettingsService:
    return AlertSettingsService(
        SqlAlchemyAlertSettingsTransaction(session), now=lambda: datetime.now(UTC).replace(tzinfo=None),
    )


def get_billing_export_service(session: Annotated[Session, Depends(get_db_session)]) -> BillingExportService:
    return BillingExportService(SqlAlchemyBillingExportRepository(session))


def get_campaign_cost_service(session: Annotated[Session, Depends(get_db_session)]) -> CampaignCostService:
    return CampaignCostService(
        SqlAlchemyCampaignCostTransaction(session), now=lambda: datetime.now(UTC).replace(tzinfo=None),
    )


def get_margin_masters_service(session: Annotated[Session, Depends(get_db_session)]) -> MarginMastersService:
    return MarginMastersService(SqlAlchemyMarginMastersTransaction(session))
