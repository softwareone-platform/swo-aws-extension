import logging
from abc import ABC
from typing import override

from mpt_extension_sdk.mpt_http.base import MPTClient
from mpt_extension_sdk.mpt_http.mpt import update_order

from swo_aws_extension.config import Config
from swo_aws_extension.constants import TerminationPhasesEnum
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.base import BasePhaseStep
from swo_aws_extension.flows.steps.errors import SkipStepError, UnexpectedStopError
from swo_aws_extension.parameters import get_termination_phase, set_termination_phase

logger = logging.getLogger(__name__)


def check_termination_phase(context: InitialAWSContext, phase: TerminationPhasesEnum) -> None:
    """Raise SkipStepError when the termination phase of the order is not the phase."""
    current_phase = get_termination_phase(context.order)
    if current_phase != phase:
        raise SkipStepError(
            f"{context.order_id} - Next - Current termination phase is '{current_phase}', skipping"
            f" as it is not '{phase}'"
        )


def move_to_termination_phase(context: InitialAWSContext, phase: TerminationPhasesEnum) -> None:
    """Set the termination phase on the order without saving the order."""
    context.order = set_termination_phase(context.order, phase)


def save_termination_phase(
    client: MPTClient, context: InitialAWSContext, next_phase: TerminationPhasesEnum
) -> None:
    """Set the next_phase as the termination phase and save the order parameters."""
    context.order = set_termination_phase(context.order, next_phase)
    context.order = update_order(client, context.order_id, parameters=context.order["parameters"])
    logger.info("%s - Next - Termination phase moved to '%s'", context.order_id, next_phase)


class TerminationPhaseStep(BasePhaseStep, ABC):
    """Step that runs in one termination phase and then moves the order to the next phase."""

    phase: TerminationPhasesEnum
    next_phase: TerminationPhasesEnum

    def __init__(self, config: Config) -> None:
        self._config = config

    @override
    def pre_step(self, context: InitialAWSContext) -> None:
        check_termination_phase(context, self.phase)

    @override
    def post_step(self, client: MPTClient, context: InitialAWSContext) -> None:
        save_termination_phase(client, context, self.next_phase)


def build_cleanup_error(
    context: InitialAWSContext, step_name: str, resource_id: str | None, error: Exception | str
) -> UnexpectedStopError:
    """Log the error of the cleanup step_name on the resource_id and return the stop error."""
    agreement_id = (context.agreement or {}).get("id")
    logger.error(
        "%s - Termination cleanup step '%s' failed for agreement %s and resource %s: %s",
        context.order_id,
        step_name,
        agreement_id,
        resource_id,
        error,
    )
    return UnexpectedStopError(
        f"Termination cleanup: {step_name}",
        f"{context.order_id} - Step '{step_name}' failed for agreement {agreement_id} and"
        f" resource {resource_id}: {error}",
    )
