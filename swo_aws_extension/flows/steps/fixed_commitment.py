import datetime as dt
import logging
from typing import override

from mpt_extension_sdk.mpt_http.base import MPTClient
from mpt_extension_sdk.mpt_http.mpt import update_order

from swo_aws_extension.constants import (
    ResponsibilityTransferStatus,
    ServicePeriodTypeEnum,
    TerminationPhasesEnum,
)
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.base import BasePhaseStep
from swo_aws_extension.flows.steps.crm_tickets.commitment_removal import request_commitment_removal
from swo_aws_extension.flows.steps.errors import AlreadyProcessedStepError, ScheduleStepError
from swo_aws_extension.flows.steps.termination_phase import (
    check_termination_phase,
    move_to_termination_phase,
)
from swo_aws_extension.flows.termination_detection import (
    get_loaded_active_handshakes,
    select_active_service_period,
)
from swo_aws_extension.flows.termination_utils import (
    get_responsibility_transfer,
    skip_to_cleanup,
    store_scheduled_end_date,
)
from swo_aws_extension.parameters import (
    get_relationship_end_date,
    get_responsibility_transfer_id,
)

logger = logging.getLogger(__name__)


class ProcessFixedCommitment(BasePhaseStep):
    """Waits until no fixed commitment handshake is active before the withdrawal."""

    def __init__(self, config) -> None:
        self._config = config

    @override
    def pre_step(self, context: InitialAWSContext) -> None:
        """Skip the step outside its phase or when the relationship end date is stored."""
        check_termination_phase(context, TerminationPhasesEnum.PROCESS_FIXED_COMMITMENT)
        saved_end_date = get_relationship_end_date(context.order)
        if saved_end_date:
            move_to_termination_phase(context, TerminationPhasesEnum.PROCESS_NOTICE_PERIOD)
            raise AlreadyProcessedStepError(
                f"{context.order_id} - Next - Responsibility transfer end date already "
                f"known: {saved_end_date}."
            )

    @override
    def process(self, client: MPTClient, context: InitialAWSContext) -> None:
        """Request the commitment removal and wait while a fixed commitment is active."""
        if not self._is_transfer_ready_for_withdrawal(context):
            return
        service_period = select_active_service_period(
            context.order_id,
            get_loaded_active_handshakes(context),
            dt.datetime.now(dt.UTC),
            ServicePeriodTypeEnum.FIXED_COMMITMENT_PERIOD,
        )
        if service_period:
            request_commitment_removal(client, self._config, context, service_period)
            raise ScheduleStepError(
                f"{context.order_id} - Wait - 1 year commitment handshake"
                f" {service_period.handshake_id} is active until {service_period.end_date}."
            )
        logger.info("%s - No active fixed commitment handshake", context.order_id)
        move_to_termination_phase(context, TerminationPhasesEnum.PROCESS_NOTICE_PERIOD)

    @override
    def post_step(self, client: MPTClient, context: InitialAWSContext) -> None:
        """Persist the fulfillment parameters after the step processing."""
        context.order = update_order(
            client, context.order_id, parameters=context.order["parameters"]
        )
        logger.info("%s - Completed - fixed commitment step completed", context.order_id)

    def _is_transfer_ready_for_withdrawal(self, context: InitialAWSContext) -> bool:
        transfer_id = get_responsibility_transfer_id(context.order)
        if not transfer_id:
            skip_to_cleanup(context, "Responsibility transfer ID is missing in the order")
            return False
        transfer = get_responsibility_transfer(context, transfer_id)
        if store_scheduled_end_date(context, transfer):
            return False
        status = transfer.get("Status")
        if status != ResponsibilityTransferStatus.ACCEPTED:
            skip_to_cleanup(context, f"Responsibility transfer {transfer_id} status is {status}")
            return False
        return True
