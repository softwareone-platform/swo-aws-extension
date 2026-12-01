import pytest
from mpt_extension_sdk.mpt_http.wrap_http_error import MPTError

from swo_aws_extension.constants import TerminationPhaseEnum, TerminationScenario
from swo_aws_extension.flows.steps.errors import UnexpectedStopError
from swo_aws_extension.flows.steps.termination.linked_subscriptions import (
    TERMINATION_REASON,
    TerminateLinkedAccountSubscriptions,
)

MODULE = "swo_aws_extension.flows.steps.termination.linked_subscriptions"
MASTER_PAYER_ID = "225989344502"


@pytest.fixture
def linked_context(terminate_context_factory):
    context = terminate_context_factory(
        termination_phase=TerminationPhaseEnum.TERMINATE_LINKED_SUBSCRIPTIONS
    )
    context.termination_scenario = TerminationScenario.NO_COMMITMENT
    return context


@pytest.fixture
def mock_get_agreement(mocker):
    return mocker.patch(
        f"{MODULE}.get_agreement",
        autospec=True,
        return_value={
            "subscriptions": [
                {
                    "id": "SUB-MASTER",
                    "externalIds": {"vendor": MASTER_PAYER_ID},
                    "status": "Active",
                },
                {"id": "SUB-OPEN", "externalIds": {"vendor": "111111111111"}, "status": "Active"},
                {
                    "id": "SUB-DONE",
                    "externalIds": {"vendor": "222222222222"},
                    "status": "Terminated",
                },
                {
                    "id": "SUB-EXPIRED",
                    "externalIds": {"vendor": "333333333333"},
                    "status": "Expired",
                },
                {
                    "id": "SUB-CLOSING",
                    "externalIds": {"vendor": "444444444444"},
                    "status": "Terminating",
                },
            ]
        },
    )


@pytest.fixture
def mock_terminate_subscription(mocker):
    return mocker.patch(f"{MODULE}.terminate_subscription", autospec=True)


def test_terminates_open_linked_subscriptions(
    config, linked_context, mock_get_agreement, mock_terminate_subscription, mpt_client
):
    step = TerminateLinkedAccountSubscriptions(config)

    step.process(mpt_client, linked_context)  # act

    mock_terminate_subscription.assert_called_once_with(mpt_client, "SUB-OPEN", TERMINATION_REASON)


def test_stops_on_mpt_error(
    config, linked_context, mock_get_agreement, mock_terminate_subscription, mpt_client
):
    mock_terminate_subscription.side_effect = MPTError("boom")
    step = TerminateLinkedAccountSubscriptions(config)

    with pytest.raises(UnexpectedStopError):
        step.process(mpt_client, linked_context)
