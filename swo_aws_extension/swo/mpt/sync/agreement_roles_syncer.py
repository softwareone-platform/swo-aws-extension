from typing import override

from mpt_api_client.exceptions import MPTError
from mpt_extension_sdk.mpt_http.base import MPTClient
from mpt_extension_sdk.mpt_http.mpt import update_agreement

from swo_aws_extension.config import Config, get_config
from swo_aws_extension.constants import (
    CRM_TICKET_RESOLVED_STATE,
    CustomerRolesDeployed,
    FulfillmentParametersEnum,
    ParamPhasesEnum,
    SupportTypesEnum,
)
from swo_aws_extension.logger import get_logger
from swo_aws_extension.parameters import (
    get_crm_roles_sync_ticket_id,
    get_customer_roles_deployed,
    get_support_type,
    get_technical_contact_info,
)
from swo_aws_extension.swo.cloud_orchestrator.client import CloudOrchestratorClient
from swo_aws_extension.swo.cloud_orchestrator.errors import CloudOrchestratorError
from swo_aws_extension.swo.crm_service.client import get_service_client
from swo_aws_extension.swo.crm_service.errors import CRMError
from swo_aws_extension.swo.mpt.sync.agreement_onboard_syncer import (
    AgreementOnboardSyncer,
    is_onboard_needed,
)
from swo_aws_extension.swo.mpt.sync.base import AgreementProcessor, AgreementType
from swo_aws_extension.swo.mpt.sync.roles_removed_ticket import build_email_body, create_ticket
from swo_aws_extension.swo.notifications.email import EmailNotificationManager
from swo_aws_extension.swo.notifications.teams import TeamsNotificationManager
from swo_aws_extension.swo.notifications.templates.roles_not_deployed import (
    ROLES_NOT_DEPLOYED_TEMPLATE,
)

logger = get_logger(__name__)


def _notify_error(agreement_id: str, message: str) -> None:
    TeamsNotificationManager().send_exception(
        f"{agreement_id} - Synchronize customer roles", message
    )


class AgreementRolesSyncer(AgreementProcessor):
    """Synchronizes the customer roles deployment status of an agreement."""

    def __init__(self, mpt_client: MPTClient, *, dry_run: bool):
        self.mpt_client = mpt_client
        self.dry_run = dry_run
        self._onboard_syncer = AgreementOnboardSyncer(mpt_client, dry_run=dry_run)

    @override
    def _process(self, agreement: AgreementType) -> None:
        config = get_config()
        try:
            roles_deployed = (
                CustomerRolesDeployed.YES
                if CloudOrchestratorClient(config).get_bootstrap_role_status(
                    agreement.get("externalIds", {}).get("vendor", "")
                )["deployed"]
                else CustomerRolesDeployed.NO_DEPLOYED
            )
        except CloudOrchestratorError:
            msg = "Error checking customer roles"
            logger.exception(msg)
            _notify_error(agreement["id"], msg)
            return

        stored_roles_deployed = get_customer_roles_deployed(agreement)
        try:
            create_new_ticket = roles_deployed == CustomerRolesDeployed.NO_DEPLOYED and (
                self._is_new_ticket_allowed(agreement, stored_roles_deployed)
            )
        except CRMError:
            logger.exception(
                "Failed to read customer roles ticket %s", get_crm_roles_sync_ticket_id(agreement)
            )
            return
        if create_new_ticket and not self._create_ticket(agreement, config):
            return
        if is_onboard_needed(agreement, stored_roles_deployed, roles_deployed) and (
            not self._onboard_syncer.start(agreement)
        ):
            return

        if stored_roles_deployed != roles_deployed:
            logger.info("Customer roles deployed changed to %s", roles_deployed)
            self._update_parameter(
                agreement, FulfillmentParametersEnum.CUSTOMER_ROLES_DEPLOYED, roles_deployed
            )

    def _is_new_ticket_allowed(
        self, agreement: AgreementType, stored_roles_deployed: str | None
    ) -> bool:
        ticket_id = get_crm_roles_sync_ticket_id(agreement)
        if stored_roles_deployed == CustomerRolesDeployed.YES:
            return not ticket_id or not self._is_ticket_open(agreement["id"], ticket_id)
        is_ples = get_support_type(agreement) == SupportTypesEnum.PARTNER_LED_SUPPORT
        return is_ples and not ticket_id

    def _is_ticket_open(self, agreement_id: str, ticket_id: str) -> bool:
        ticket = get_service_client().get_service_request(agreement_id, ticket_id)
        return ticket.get("state") != CRM_TICKET_RESOLVED_STATE

    def _create_ticket(self, agreement: AgreementType, config: Config) -> bool:
        if self.dry_run:
            logger.info("Dry run mode - skipping customer roles ticket creation")
            return True
        try:
            ticket_id = create_ticket(agreement)
        except CRMError:
            msg = "Failed to create the customer roles ticket"
            logger.exception(msg)
            _notify_error(agreement["id"], msg)
            return False
        ticket_stored = self._update_parameter(
            agreement,
            FulfillmentParametersEnum.CRM_ROLES_SYNC_TICKET_ID,
            ticket_id,
            failure_message=(
                f"Customer roles ticket {ticket_id} was created but could not be stored. "
                f"Store it in {FulfillmentParametersEnum.CRM_ROLES_SYNC_TICKET_ID} "
                "before the next run"
            ),
        )
        if ticket_stored and get_support_type(agreement) == SupportTypesEnum.PARTNER_LED_SUPPORT:
            self._send_email(agreement, config)
        return True

    def _send_email(self, agreement: AgreementType, config: Config) -> None:
        recipient = get_technical_contact_info(agreement).get("email")
        if not recipient:
            logger.warning("No technical contact email - skipping customer roles email")
            return
        if EmailNotificationManager(config).send_email(
            [recipient], ROLES_NOT_DEPLOYED_TEMPLATE.subject, build_email_body(agreement)
        ):
            logger.info("Customer roles email sent to the technical contact")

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
