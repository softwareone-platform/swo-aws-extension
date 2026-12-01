import pytest

from swo_aws_extension.constants import (
    ChannelHandshakeDeployed,
    OrderCompletedTemplate,
    TerminationPhaseEnum,
)
from swo_aws_extension.flows.steps.errors import SkipStepError
from swo_aws_extension.flows.steps.termination.complete import CompleteScenarioTermination


@pytest.fixture
def mock_switch_to_complete(mocker):
    return mocker.patch(
        "swo_aws_extension.flows.steps.termination.complete.switch_order_status_to_complete",
        autospec=True,
    )


def test_pre_step_skips_before_completion_phase(config, terminate_context_factory):
    context = terminate_context_factory(termination_phase=TerminationPhaseEnum.WAIT_CLEANUP_DATE)
    step = CompleteScenarioTermination(config)

    with pytest.raises(SkipStepError):
        step.pre_step(context)


def test_pre_step_runs_in_completion_phase(config, terminate_context_factory, caplog):
    context = terminate_context_factory(termination_phase=TerminationPhaseEnum.COMPLETE_ORDER)
    step = CompleteScenarioTermination(config)

    step.pre_step(context)  # act

    assert caplog.messages == [
        "ORD-0792-5000-2253-4210 - Next - Starting Terminate order completion step"
    ]


@pytest.mark.parametrize(
    ("handshake_approved", "expected_template"),
    [
        (ChannelHandshakeDeployed.YES, OrderCompletedTemplate.TERMINATION),
        (
            ChannelHandshakeDeployed.NO_DEPLOYED,
            OrderCompletedTemplate.TERMINATION_WITHOUT_HANDSHAKE,
        ),
    ],
)
def test_process_completes_with_handshake_template(
    config,
    terminate_context_factory,
    mpt_client,
    mock_switch_to_complete,
    handshake_approved,
    expected_template,
):
    context = terminate_context_factory(channel_handshake_approved=handshake_approved)
    step = CompleteScenarioTermination(config)

    step.process(mpt_client, context)  # act

    mock_switch_to_complete.assert_called_once_with(mpt_client, context, expected_template)


def test_post_step_logs_completion(config, terminate_context_factory, mpt_client, caplog):
    context = terminate_context_factory()
    step = CompleteScenarioTermination(config)

    step.post_step(mpt_client, context)  # act

    assert caplog.messages == [
        "ORD-0792-5000-2253-4210 - Completed - Termination order has been completed successfully"
    ]
