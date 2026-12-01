import logging
from abc import ABC
from typing import override

from mpt_extension_sdk.mpt_http.base import MPTClient
from mpt_extension_sdk.mpt_http.mpt import update_order

from swo_aws_extension.config import Config
from swo_aws_extension.constants import TerminationPhaseEnum, TerminationScenario
from swo_aws_extension.flows.order import TerminateContext
from swo_aws_extension.flows.steps.base import BasePhaseStep
from swo_aws_extension.flows.steps.errors import AlreadyProcessedStepError, SkipStepError
from swo_aws_extension.parameters import set_termination_phase

logger = logging.getLogger(__name__)

ALL_TERMINATION_SCENARIOS = frozenset(TerminationScenario)


def check_termination_phase(
    context: TerminateContext,
    phase: TerminationPhaseEnum,
    next_phase: TerminationPhaseEnum,
    scenarios: frozenset[TerminationScenario],
) -> None:
    """Raise when the step of the phase does not run for the context.

    Raises:
        SkipStepError: The termination phase of the order is not the phase.
        AlreadyProcessedStepError: The scenarios do not hold the scenario of the context.
            The order moves to the next_phase before the error.
    """
    if context.termination_phase != phase:
        raise SkipStepError(
            f"{context.order_id} - Next - Termination phase is '{context.termination_phase}',"
            f" not '{phase}'. Skipping step"
        )
    if context.termination_scenario not in scenarios:
        context.order = set_termination_phase(context.order, next_phase)
        raise AlreadyProcessedStepError(
            f"{context.order_id} - Next - Scenario '{context.termination_scenario}' does not"
            f" use phase '{phase}'. Moving to phase '{next_phase}'"
        )


def advance_termination_phase(
    client: MPTClient, context: TerminateContext, next_phase: TerminationPhaseEnum
) -> None:
    """Set the next_phase on the order and save the order parameters."""
    context.order = set_termination_phase(context.order, next_phase)
    context.order = update_order(client, context.order_id, parameters=context.order["parameters"])
    logger.info("%s - Next - Termination phase moved to '%s'", context.order_id, next_phase)


class TerminationPhaseStep(BasePhaseStep, ABC):
    """Step that runs in one termination phase for the scenarios of the step."""

    phase: TerminationPhaseEnum
    next_phase: TerminationPhaseEnum
    scenarios: frozenset[TerminationScenario] = ALL_TERMINATION_SCENARIOS

    def __init__(self, config: Config) -> None:
        self._config = config

    @override
    def pre_step(self, context: TerminateContext) -> None:
        check_termination_phase(context, self.phase, self.next_phase, self.scenarios)

    @override
    def post_step(self, client: MPTClient, context: TerminateContext) -> None:
        advance_termination_phase(client, context, self.next_phase)
