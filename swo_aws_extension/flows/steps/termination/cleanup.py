import logging
from http import HTTPStatus
from typing import override

import requests
from mpt_extension_sdk.mpt_http.base import MPTClient
from mpt_extension_sdk.mpt_http.mpt import update_order

from swo_aws_extension.aws.errors import AWSError
from swo_aws_extension.constants import DeploymentStatusEnum, TerminationPhaseEnum
from swo_aws_extension.flows.cloud_orchestrator_utils import (
    check_onboard_status,
    get_offboard_request,
    offboard,
)
from swo_aws_extension.flows.order import TerminateContext
from swo_aws_extension.flows.steps.errors import ScheduleStepError, UnexpectedStopError
from swo_aws_extension.flows.steps.termination.phase import TerminationPhaseStep
from swo_aws_extension.parameters import (
    get_billing_group_arn,
    get_mpa_account_id,
    get_offboard_execution_arn,
    get_relationship_id,
    set_offboard_execution_arn,
)
from swo_aws_extension.swo.cloud_orchestrator.errors import (
    CloudOrchestratorError,
    CloudOrchestratorHttpError,
)

logger = logging.getLogger(__name__)

OFFBOARD_PENDING_MARKER = "offboardPending"


def _save_offboard_execution_arn(
    client: MPTClient, context: TerminateContext, execution_arn: str
) -> None:
    context.order = set_offboard_execution_arn(context.order, execution_arn)
    context.order = update_order(client, context.order_id, parameters=context.order["parameters"])


def _is_rejected_request(error: Exception) -> bool:
    """Whether Cloud Orchestrator rejected the request with a 4xx response.

    A timeout, a connection error or a 5xx response MAY come after Cloud Orchestrator
    accepted the request, so these errors do not count as rejected.
    """
    if not isinstance(error, CloudOrchestratorHttpError):
        return False
    return HTTPStatus.BAD_REQUEST <= error.status_code < HTTPStatus.INTERNAL_SERVER_ERROR


class RemoveCustomerScripts(TerminationPhaseStep):
    """Offboards the customer in Cloud Orchestrator and waits for the offboarding to finish.

    The step saves a pending marker on the order before it calls Cloud Orchestrator. Then
    it saves the execution ARNs of the offboarding. A later run that finds the marker
    without ARNs MUST NOT call the offboarding again, because the first call may have started.
    Only a call that Cloud Orchestrator rejects with a 4xx response clears the marker.
    """

    phase = TerminationPhaseEnum.REMOVE_CUSTOMER_SCRIPTS
    next_phase = TerminationPhaseEnum.REMOVE_PARTNER_CENTRAL_CUSTOMER

    @override
    def process(self, client: MPTClient, context: TerminateContext) -> None:
        stored_execution_arns = get_offboard_execution_arn(context.order)
        if stored_execution_arns == OFFBOARD_PENDING_MARKER:
            raise UnexpectedStopError(
                "Customer offboarding not confirmed",
                f"{context.order_id} - A previous run started the offboarding call for master"
                f" payer {get_mpa_account_id(context.order)} but did not save its executions."
                f" Check Cloud Orchestrator for this master payer. Then set"
                f" offboardExecutionArn to the execution ARNs, or clear it to call the"
                f" offboarding again. It is not confirmed that a repeated offboard call is"
                f" safe (TDR Q8).",
            )
        if stored_execution_arns:
            self._check_offboard(context, stored_execution_arns.split(","))
            return
        self._start_offboard(client, context)

    def _start_offboard(self, client: MPTClient, context: TerminateContext) -> None:
        _save_offboard_execution_arn(client, context, OFFBOARD_PENDING_MARKER)
        try:
            execution_arns = offboard(self._config, get_offboard_request(context))
        except (CloudOrchestratorError, requests.RequestException) as error:
            if _is_rejected_request(error):
                _save_offboard_execution_arn(client, context, "")
            raise UnexpectedStopError(
                "Customer offboarding",
                f"{context.order_id} - Cloud Orchestrator failed to start the offboarding: {error}",
            ) from error
        if not execution_arns:
            context.order = set_offboard_execution_arn(context.order, "")
            logger.warning(
                "%s - Offboarding returned no execution to follow. Continuing", context.order_id
            )
            return
        _save_offboard_execution_arn(client, context, ",".join(execution_arns))
        raise ScheduleStepError(
            f"{context.order_id} - Wait - Offboarding started with executions {execution_arns}"
        )

    def _check_offboard(self, context: TerminateContext, execution_arns: list[str]) -> None:
        try:
            statuses = {
                check_onboard_status(self._config, context, execution_arn)
                for execution_arn in execution_arns
            }
        except CloudOrchestratorError as error:
            raise UnexpectedStopError(
                "Customer offboarding",
                f"{context.order_id} - Cloud Orchestrator failed to return the offboarding"
                f" status: {error}",
            ) from error
        if DeploymentStatusEnum.FAILED.value in statuses:
            raise UnexpectedStopError(
                "Customer offboarding failed",
                f"{context.order_id} - Offboarding failed in Cloud Orchestrator for executions"
                f" {execution_arns}",
            )
        if statuses != {DeploymentStatusEnum.SUCCEEDED.value}:
            raise ScheduleStepError(
                f"{context.order_id} - Wait - Offboarding statuses are {sorted(statuses)}"
            )
        logger.info("%s - Offboarding completed", context.order_id)


class RemovePartnerCentralCustomer(TerminationPhaseStep):
    """Deletes the Partner Central relationship of the customer."""

    phase = TerminationPhaseEnum.REMOVE_PARTNER_CENTRAL_CUSTOMER
    next_phase = TerminationPhaseEnum.REMOVE_BILLING_GROUP

    @override
    def process(self, client: MPTClient, context: TerminateContext) -> None:
        relationship_id = get_relationship_id(context.order)
        if not relationship_id:
            logger.info("%s - No Partner Central relationship to delete", context.order_id)
            return
        apn_client = context.aws_apn_client
        try:
            is_deleted = apn_client.delete_relationship_in_partner_central(
                apn_client.get_program_management_id_by_account(context.pm_account_id),
                relationship_id,
            )
        except AWSError as error:
            raise UnexpectedStopError(
                "Partner Central relationship removal",
                f"{context.order_id} - Failed to delete relationship {relationship_id}: {error}",
            ) from error
        logger.info(
            "%s - Partner Central relationship %s deleted: %s",
            context.order_id,
            relationship_id,
            is_deleted,
        )


class RemoveBillingGroup(TerminationPhaseStep):
    """Deletes the billing group of the customer."""

    phase = TerminationPhaseEnum.REMOVE_BILLING_GROUP
    next_phase = TerminationPhaseEnum.TERMINATE_LINKED_SUBSCRIPTIONS

    @override
    def process(self, client: MPTClient, context: TerminateContext) -> None:
        billing_group_arn = get_billing_group_arn(context.order)
        logger.info(
            "%s - Open question Q15: the final invoice can still need billing group %s",
            context.order_id,
            billing_group_arn,
        )
        if not billing_group_arn:
            logger.info("%s - No billing group to delete", context.order_id)
            return
        try:
            context.aws_client.delete_billing_group(billing_group_arn)
        except AWSError as error:
            raise UnexpectedStopError(
                "Billing group removal",
                f"{context.order_id} - Failed to delete billing group {billing_group_arn}: {error}",
            ) from error
        logger.info("%s - Billing group %s deleted", context.order_id, billing_group_arn)
