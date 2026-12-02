from typing import override

from mpt_api_client.exceptions import MPTError
from mpt_extension_sdk.mpt_http.base import MPTClient
from mpt_extension_sdk.mpt_http.mpt import update_agreement

from swo_aws_extension.config import get_config
from swo_aws_extension.constants import (
    CustomerRolesDeployed,
    DeploymentStatusEnum,
    FulfillmentParametersEnum,
    ParamPhasesEnum,
)
from swo_aws_extension.flows.cloud_orchestrator_utils import (
    get_agreement_onboard_request,
    onboard,
)
from swo_aws_extension.logger import get_logger
from swo_aws_extension.parameters import (
    get_crm_roles_sync_ticket_id,
    get_execution_arn,
    get_roles_sync_onboard_status,
    is_migration_order,
)
from swo_aws_extension.swo.cloud_orchestrator.client import CloudOrchestratorClient
from swo_aws_extension.swo.cloud_orchestrator.errors import CloudOrchestratorError
from swo_aws_extension.swo.mpt.sync.base import AgreementProcessor, AgreementType
from swo_aws_extension.swo.notifications.teams import TeamsNotificationManager

logger = get_logger(__name__)

_IN_PROGRESS_STATUSES = frozenset((DeploymentStatusEnum.PENDING, DeploymentStatusEnum.RUNNING))


def _notify_error(agreement_id: str, message: str) -> None:
    TeamsNotificationManager().send_exception(
        f"{agreement_id} - Synchronize services onboarding", message
    )


def is_onboard_needed(
    agreement: AgreementType, stored_roles_deployed: str | None, roles_deployed: str
) -> bool:
    """Return whether the customer roles were deployed again and the services need onboarding."""
    roles_restored = (
        stored_roles_deployed == CustomerRolesDeployed.NO_DEPLOYED
        and roles_deployed == CustomerRolesDeployed.YES
    )
    if not roles_restored:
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
        arn_stored = self._update_parameter(
            agreement,
            FulfillmentParametersEnum.EXECUTION_ARN,
            execution_arn,
            failure_message=(
                f"Services onboarding {execution_arn} was started but could not be stored. "
                f"Store it in {FulfillmentParametersEnum.EXECUTION_ARN} and set "
                f"{FulfillmentParametersEnum.ROLES_SYNC_ONBOARD_STATUS} to "
                f"{DeploymentStatusEnum.PENDING} before the next run"
            ),
        )
        if arn_stored:
            self._update_parameter(
                agreement,
                FulfillmentParametersEnum.ROLES_SYNC_ONBOARD_STATUS,
                DeploymentStatusEnum.PENDING,
                failure_message=(
                    f"Services onboarding {execution_arn} was started but its status could "
                    f"not be stored. Set {FulfillmentParametersEnum.ROLES_SYNC_ONBOARD_STATUS} "
                    f"to {DeploymentStatusEnum.PENDING} before the next run"
                ),
            )
        return True

    @override
    def _process(self, agreement: AgreementType) -> None:
        stored_status = get_roles_sync_onboard_status(agreement)
        if stored_status not in _IN_PROGRESS_STATUSES:
            return
        execution_arn = get_execution_arn(agreement)
        try:
            execution = CloudOrchestratorClient(get_config()).get_deployment_status(execution_arn)
        except CloudOrchestratorError:
            msg = f"Failed to check the services onboarding {execution_arn}"
            logger.exception(msg)
            _notify_error(agreement["id"], msg)
            return
        status = (execution.get("status") or "").lower()
        logger.info("Services onboarding %s status is %s", execution_arn, status)
        if status not in DeploymentStatusEnum:
            logger.warning("Unexpected services onboarding status %s", status)
            return
        if status == stored_status:
            return
        if status == DeploymentStatusEnum.FAILED:
            _notify_error(
                agreement["id"], f"Services onboarding {execution_arn} failed in Cloud Orchestrator"
            )
        self._update_parameter(
            agreement, FulfillmentParametersEnum.ROLES_SYNC_ONBOARD_STATUS, status
        )

    def _update_parameter(
        self,
        agreement: AgreementType,
        external_id: str,
        parameter_value: str,
        *,
        failure_message: str | None = None,
    ) -> bool:
        if self.dry_run:
            logger.info("Dry run mode - skipping update of %s to %s", external_id, parameter_value)
            return True
        try:
            update_agreement(
                self.mpt_client,
                agreement["id"],
                parameters={
                    ParamPhasesEnum.FULFILLMENT.value: [
                        {"externalId": external_id, "value": parameter_value}
                    ]
                },
            )
        except MPTError:
            msg = failure_message or f"Failed to update agreement parameter {external_id}"
            logger.exception(msg)
            _notify_error(agreement["id"], msg)
            return False
        return True
