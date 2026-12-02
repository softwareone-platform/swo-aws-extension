import datetime as dt
from typing import Any, override

from mpt_extension_sdk.mpt_http.base import MPTClient

from swo_aws_extension.config import get_config
from swo_aws_extension.constants import (
    CustomerRolesDeployed,
    DeploymentStatusEnum,
    FulfillmentParametersEnum,
)
from swo_aws_extension.flows.cloud_orchestrator_utils import (
    get_agreement_onboard_request,
    onboard,
)
from swo_aws_extension.logger import get_logger
from swo_aws_extension.parameters import (
    get_agreement_sync,
    get_crm_roles_sync_ticket_id,
    is_migration_order,
)
from swo_aws_extension.swo.cloud_orchestrator.client import CloudOrchestratorClient
from swo_aws_extension.swo.cloud_orchestrator.errors import CloudOrchestratorError
from swo_aws_extension.swo.mpt.sync.base import AgreementProcessor, AgreementType
from swo_aws_extension.swo.notifications.teams import TeamsNotificationManager

logger = get_logger(__name__)

_IN_PROGRESS_STATUSES = frozenset((DeploymentStatusEnum.PENDING, DeploymentStatusEnum.RUNNING))
_NOTIFICATION_TITLE = "Synchronize services onboarding"


def _notify_error(agreement_id: str, message: str) -> None:
    TeamsNotificationManager().send_exception(f"{agreement_id} - {_NOTIFICATION_TITLE}", message)


def _get_onboarding_data(agreement: AgreementType) -> dict[str, Any]:
    return get_agreement_sync(agreement).get("onboarding") or {}


def _read_onboard_status(
    agreement_id: str,
    previous_onboarding_status: str,
    onboarding_execution_arn: str | None,
) -> str | None:
    if not onboarding_execution_arn:
        msg = (
            f"Services onboarding status is {previous_onboarding_status} "
            "but no execution ARN is stored. "
            f"Store it in {FulfillmentParametersEnum.AGREEMENT_SYNC}.onboarding.onboardingArn"
        )
        logger.error(msg)
        _notify_error(agreement_id, msg)
        return None
    try:
        execution = CloudOrchestratorClient(get_config()).get_deployment_status(
            onboarding_execution_arn
        )
    except CloudOrchestratorError:
        msg = f"Failed to check the services onboarding {onboarding_execution_arn}"
        logger.exception(msg)
        _notify_error(agreement_id, msg)
        return None
    onboarding_status = (execution.get("status") or "").lower()
    if onboarding_status not in DeploymentStatusEnum:
        msg = (
            f"Unexpected services onboarding status '{onboarding_status}' "
            f"for {onboarding_execution_arn}"
        )
        logger.warning(msg)
        _notify_error(agreement_id, msg)
        return None
    logger.info("Services onboarding %s status is %s", onboarding_execution_arn, onboarding_status)
    return onboarding_status


def is_onboard_needed(
    agreement: AgreementType, stored_roles_deployed: str | None, roles_deployed: str
) -> bool:
    """Return whether the customer roles were deployed again and the services need onboarding."""
    roles_restored = (
        stored_roles_deployed == CustomerRolesDeployed.NO_DEPLOYED
        and roles_deployed == CustomerRolesDeployed.YES
    )
    # Only an onboarding that is still pending or running stops a new one.
    # A completed onboarding does not need to be cleared first: start()
    # replaces the whole onboarding data, so the old status is overwritten.
    if not roles_restored or _get_onboarding_data(agreement).get("status") in _IN_PROGRESS_STATUSES:
        return False
    return not is_migration_order(agreement) or bool(get_crm_roles_sync_ticket_id(agreement))


class AgreementOnboardSyncer(AgreementProcessor):
    """Starts the services onboarding after the roles return and checks its status."""

    def __init__(self, mpt_client: MPTClient, *, dry_run: bool):
        self.mpt_client = mpt_client
        self.dry_run = dry_run

    def start(self, agreement: AgreementType) -> bool:
        """Start the services onboarding and return whether the roles sync can continue."""
        onboard_request = get_agreement_onboard_request(agreement)
        if self.dry_run:
            logger.info(
                "Dry run mode - skipping services onboarding with request %s", onboard_request
            )
            return True
        try:
            execution_arn = onboard(get_config(), onboard_request, agreement["id"])
        except CloudOrchestratorError:
            msg = "Failed to start the services onboarding"
            logger.exception(msg)
            _notify_error(agreement["id"], msg)
            return False
        if not execution_arn:
            msg = "Services onboarding returned no execution ARN"
            logger.error(msg)
            _notify_error(agreement["id"], msg)
            return False
        logger.info("Services onboarding started with execution ARN %s", execution_arn)
        # Store the onboarding ARN in agreementSync, not in executionArn.
        # The purchase and migration flows keep their own ARNs in executionArn.
        # Writing this ARN there would replace theirs, and the migration job would
        # then check this onboarding instead of its own services upgrade.
        self._store_onboarding_data(
            agreement,
            {
                "onboardingArn": execution_arn,
                "status": DeploymentStatusEnum.PENDING,
                "startedAt": dt.datetime.now(tz=dt.UTC).isoformat(),
            },
            error_message=(
                f"Services onboarding {execution_arn} was started but could not be stored. "
                f"Store it in {FulfillmentParametersEnum.AGREEMENT_SYNC}.onboarding.onboardingArn, "
                f"set {FulfillmentParametersEnum.AGREEMENT_SYNC}.onboarding.status to "
                f"{DeploymentStatusEnum.PENDING} and "
                f"{FulfillmentParametersEnum.CUSTOMER_ROLES_DEPLOYED} to "
                f"{CustomerRolesDeployed.YES} before the next run"
            ),
        )
        return True

    @override
    def _process(self, agreement: AgreementType) -> None:
        onboarding_data = _get_onboarding_data(agreement)
        previous_onboarding_status = onboarding_data.get("status")
        if previous_onboarding_status not in _IN_PROGRESS_STATUSES:
            return
        onboarding_execution_arn = onboarding_data.get("onboardingArn")
        onboarding_status = _read_onboard_status(
            agreement["id"], previous_onboarding_status, onboarding_execution_arn
        )
        if onboarding_status is None:
            return
        if onboarding_status == previous_onboarding_status:
            return
        status_stored = self._store_onboarding_data(
            agreement,
            {**onboarding_data, "status": onboarding_status},
            error_message=(
                f"Failed to store status '{onboarding_status}' of services onboarding "
                f"{onboarding_execution_arn} in {FulfillmentParametersEnum.AGREEMENT_SYNC}"
            ),
        )
        if not status_stored:
            return
        onboarding_data["status"] = onboarding_status
        if onboarding_status == DeploymentStatusEnum.FAILED and not self.dry_run:
            _notify_error(
                agreement["id"],
                f"Services onboarding {onboarding_execution_arn} failed in Cloud Orchestrator",
            )

    def _store_onboarding_data(
        self, agreement: AgreementType, onboarding_data: dict[str, Any], error_message: str
    ) -> bool:
        current_sync_data = get_agreement_sync(agreement)
        return self._update_fulfillment_parameter(
            agreement,
            FulfillmentParametersEnum.AGREEMENT_SYNC,
            {**current_sync_data, "onboarding": onboarding_data},
            error_message=error_message,
            notification_title=_NOTIFICATION_TITLE,
        )
