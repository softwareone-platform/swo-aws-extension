import pytest

from swo_aws_extension.constants import TerminationPhaseEnum, TerminationScenario
from swo_aws_extension.flows.steps.errors import ScheduleStepError
from swo_aws_extension.flows.steps.termination.commitment_release import WaitCommitmentRelease


def test_wait_commitment_release_keeps_order_processing(
    config, terminate_context_factory, mpt_client
):
    context = terminate_context_factory(
        termination_phase=TerminationPhaseEnum.WAIT_COMMITMENT_RELEASE
    )
    context.termination_scenario = TerminationScenario.FIXED_COMMITMENT
    step = WaitCommitmentRelease(config)

    with pytest.raises(ScheduleStepError):
        step.process(mpt_client, context)
