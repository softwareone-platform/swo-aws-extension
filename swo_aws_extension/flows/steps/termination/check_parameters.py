import logging
from typing import override

from mpt_extension_sdk.mpt_http.base import MPTClient

from swo_aws_extension.constants import FulfillmentParametersEnum
from swo_aws_extension.flows.order import TerminateContext
from swo_aws_extension.flows.steps.base import BasePhaseStep
from swo_aws_extension.flows.steps.errors import UnexpectedStopError
from swo_aws_extension.parameters import get_missing_fulfillment_parameters

logger = logging.getLogger(__name__)

TERMINATION_PARAMETERS = (
    FulfillmentParametersEnum.TERMINATION_SCENARIO.value,
    FulfillmentParametersEnum.TERMINATION_PHASE.value,
    FulfillmentParametersEnum.CRM_REMOVAL_REQUEST_TICKET_ID.value,
    FulfillmentParametersEnum.OFFBOARD_EXECUTION_ARN.value,
)


class CheckTerminationParameters(BasePhaseStep):
    """Stops the termination order when the order has no termination fulfillment parameters.

    The termination steps store their state in these parameters. An order without them
    MUST stop here, because the order otherwise stays in processing with no progress.
    """

    @override
    def pre_step(self, context: TerminateContext) -> None: ...

    @override
    def process(self, client: MPTClient, context: TerminateContext) -> None:
        missing_parameters = get_missing_fulfillment_parameters(
            context.order, TERMINATION_PARAMETERS
        )
        if missing_parameters:
            missing_names = ", ".join(missing_parameters)
            raise UnexpectedStopError(
                "Termination parameters missing",
                f"{context.order_id} - The order has no fulfillment parameters"
                f" {missing_names}. Recover the order as docs/migrations.md describes:"
                f" fail the order and create a new termination order, or add the"
                f" missing parameters to the order by hand.",
            )

    @override
    def post_step(self, client: MPTClient, context: TerminateContext) -> None:
        logger.info("%s - Next - Termination parameters are present", context.order_id)
