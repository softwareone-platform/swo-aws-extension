import logging
from typing import override

import requests
from mpt_extension_sdk.mpt_http.base import MPTClient
from mpt_extension_sdk.mpt_http.mpt import update_order
from mpt_extension_sdk.mpt_http.wrap_http_error import MPTError

from swo_aws_extension.aws.errors import AWSError
from swo_aws_extension.constants import (
    DeploymentStatusEnum,
    FulfillmentParametersEnum,
    TerminationPhasesEnum,
)
from swo_aws_extension.flows.cloud_orchestrator_utils import (
    check_onboard_status,
    get_offboard_request,
    offboard,
)
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.errors import ScheduleStepError, UnexpectedStopError
from swo_aws_extension.flows.steps.termination_phase import (
    TerminationPhaseStep,
    build_cleanup_error,
)
from swo_aws_extension.parameters import (
    get_billing_group_arn,
    get_mpa_account_id,
    get_offboard_execution_arn,
    get_relationship_id,
    has_fulfillment_parameter,
    set_offboard_execution_arn,
)
from swo_aws_extension.swo.cloud_orchestrator.errors import CloudOrchestratorError

logger = logging.getLogger(__name__)

IN_PROGRESS_STATUSES = frozenset((
    DeploymentStatusEnum.PENDING.value,
    DeploymentStatusEnum.RUNNING.value,
))


def _delete_relationship(context: InitialAWSContext, relationship_id: str) -> bool:
    apn_client = context.aws_apn_client
    pma_identifier = apn_client.get_program_management_id_by_account(context.pm_account_id)
    if not pma_identifier:
        raise AWSError(f"PMA identifier not found for account {context.pm_account_id}")
    return apn_client.delete_relationship_in_partner_central(pma_identifier, relationship_id)


class OffboardCustomer(TerminationPhaseStep):
    """Offboards the customer in Cloud Orchestrator and waits until the offboarding ends."""

    phase = TerminationPhasesEnum.OFFBOARD_CUSTOMER
    next_phase = TerminationPhasesEnum.DELETE_PARTNER_CENTRAL_RELATIONSHIP
    step_name = "Cloud Orchestrator offboard"

    @override
    def process(self, client: MPTClient, context: InitialAWSContext) -> None:
        """Start the offboarding, or check the executions of the stored offboarding."""
        stored_execution_arns = get_offboard_execution_arn(context.order)
        if stored_execution_arns:
            self._check_offboard(client, context, stored_execution_arns.split(","))
            return
        if not has_fulfillment_parameter(
            context.order, FulfillmentParametersEnum.OFFBOARD_EXECUTION_ARN
        ):
            raise UnexpectedStopError(
                "Customer offboarding parameter missing",
                f"{context.order_id} - The order has no offboardExecutionArn parameter. Run the"
                f" termination parameters migration before the order offboards the customer.",
            )
        self._start_offboard(client, context)

    def _start_offboard(self, client: MPTClient, context: InitialAWSContext) -> None:
        master_payer_id = get_mpa_account_id(context.order)
        try:
            execution_arns = offboard(self._config, get_offboard_request(context))
        except (CloudOrchestratorError, requests.RequestException) as error:
            raise build_cleanup_error(context, self.step_name, master_payer_id, error) from error
        if not execution_arns:
            raise build_cleanup_error(
                context,
                self.step_name,
                master_payer_id,
                CloudOrchestratorError("The offboard response has no execution ARN"),
            )
        self._save_execution_arns(client, context, ",".join(execution_arns))
        raise ScheduleStepError(
            f"{context.order_id} - Wait - Offboarding started with executions {execution_arns}"
        )

    def _check_offboard(
        self, client: MPTClient, context: InitialAWSContext, execution_arns: list[str]
    ) -> None:
        master_payer_id = get_mpa_account_id(context.order)
        try:
            statuses = {
                check_onboard_status(self._config, context, execution_arn)
                for execution_arn in execution_arns
            }
        except (CloudOrchestratorError, requests.RequestException) as error:
            raise build_cleanup_error(context, self.step_name, master_payer_id, error) from error
        if statuses & IN_PROGRESS_STATUSES:
            # A new offboarding starts only after every execution of this one ended.
            raise ScheduleStepError(
                f"{context.order_id} - Wait - Offboarding statuses are {sorted(statuses)}"
            )
        if statuses == {DeploymentStatusEnum.SUCCEEDED.value}:
            logger.info("%s - Offboarding completed", context.order_id)
            return
        # A failed or unknown status clears the ARNs, so the next run starts a new offboarding.
        self._save_execution_arns(client, context, "")
        raise build_cleanup_error(
            context,
            self.step_name,
            master_payer_id,
            f"Offboard executions {execution_arns} ended with statuses {sorted(statuses)}",
        )

    def _save_execution_arns(
        self, client: MPTClient, context: InitialAWSContext, execution_arns: str
    ) -> None:
        context.order = set_offboard_execution_arn(context.order, execution_arns)
        try:
            context.order = update_order(
                client, context.order_id, parameters=context.order["parameters"]
            )
        except MPTError as error:
            raise build_cleanup_error(
                context,
                self.step_name,
                get_mpa_account_id(context.order),
                f"Failed to store offboardExecutionArn '{execution_arns}': {error}",
            ) from error


class DeletePartnerCentralRelationship(TerminationPhaseStep):
    """Deletes the Partner Central relationship of the customer."""

    phase = TerminationPhasesEnum.DELETE_PARTNER_CENTRAL_RELATIONSHIP
    next_phase = TerminationPhasesEnum.DELETE_BILLING_GROUP
    step_name = "Partner Central DeleteRelationship"

    @override
    def process(self, client: MPTClient, context: InitialAWSContext) -> None:
        """Delete the relationship in `relationshipId`, if the order has one."""
        relationship_id = get_relationship_id(context.order)
        if not relationship_id:
            logger.info("%s - No Partner Central relationship to delete", context.order_id)
            return
        try:
            is_deleted = _delete_relationship(context, relationship_id)
        except AWSError as error:
            raise build_cleanup_error(context, self.step_name, relationship_id, error) from error
        logger.info(
            "%s - Partner Central relationship %s deleted: %s",
            context.order_id,
            relationship_id,
            is_deleted,
        )


class DeleteBillingGroup(TerminationPhaseStep):
    """Deletes the Billing Conductor billing group of the customer."""

    phase = TerminationPhasesEnum.DELETE_BILLING_GROUP
    next_phase = TerminationPhasesEnum.COMPLETE_TERMINATION
    step_name = "Billing Conductor DeleteBillingGroup"

    @override
    def process(self, client: MPTClient, context: InitialAWSContext) -> None:
        """Delete the billing group in `billingGroupArn`, if the order has one."""
        billing_group_arn = get_billing_group_arn(context.order)
        if not billing_group_arn:
            logger.info("%s - No billing group to delete", context.order_id)
            return
        try:
            is_deleted = context.aws_client.delete_billing_group(billing_group_arn)
        except AWSError as error:
            raise build_cleanup_error(context, self.step_name, billing_group_arn, error) from error
        logger.info(
            "%s - Billing group %s deleted: %s", context.order_id, billing_group_arn, is_deleted
        )
