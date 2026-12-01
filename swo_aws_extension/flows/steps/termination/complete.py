import logging
from typing import override

from mpt_extension_sdk.mpt_http.base import MPTClient

from swo_aws_extension.config import Config
from swo_aws_extension.constants import (
    ChannelHandshakeDeployed,
    OrderCompletedTemplate,
    TerminationPhaseEnum,
)
from swo_aws_extension.flows.order import TerminateContext
from swo_aws_extension.flows.order_utils import switch_order_status_to_complete
from swo_aws_extension.flows.steps.base import BasePhaseStep
from swo_aws_extension.flows.steps.errors import SkipStepError
from swo_aws_extension.parameters import get_channel_handshake_approval_status

logger = logging.getLogger(__name__)


class CompleteScenarioTermination(BasePhaseStep):
    """Completes the termination order once the order reaches the completion phase."""

    def __init__(self, config: Config):
        self._config = config

    @override
    def pre_step(self, context: TerminateContext) -> None:
        if context.termination_phase != TerminationPhaseEnum.COMPLETE_ORDER:
            raise SkipStepError(
                f"{context.order_id} - Next - Termination phase is"
                f" '{context.termination_phase}'. The order is not ready to complete"
            )
        logger.info("%s - Next - Starting Terminate order completion step", context.order_id)

    @override
    def process(self, client: MPTClient, context: TerminateContext) -> None:
        if get_channel_handshake_approval_status(context.order) == ChannelHandshakeDeployed.YES:
            template = OrderCompletedTemplate.TERMINATION
        else:
            template = OrderCompletedTemplate.TERMINATION_WITHOUT_HANDSHAKE
        switch_order_status_to_complete(client, context, template)

    @override
    def post_step(self, client: MPTClient, context: TerminateContext) -> None:
        logger.info(
            "%s - Completed - Termination order has been completed successfully", context.order_id
        )
