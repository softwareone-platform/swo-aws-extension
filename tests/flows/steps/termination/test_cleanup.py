from http import HTTPStatus

import pytest
import requests

from swo_aws_extension.aws.errors import AWSError
from swo_aws_extension.constants import TerminationPhaseEnum, TerminationScenario
from swo_aws_extension.flows.steps.errors import ScheduleStepError, UnexpectedStopError
from swo_aws_extension.flows.steps.termination.cleanup import (
    OFFBOARD_PENDING_MARKER,
    RemoveBillingGroup,
    RemoveCustomerScripts,
    RemovePartnerCentralCustomer,
)
from swo_aws_extension.parameters import get_offboard_execution_arn
from swo_aws_extension.swo.cloud_orchestrator.errors import (
    CloudOrchestratorError,
    CloudOrchestratorHttpError,
    CloudOrchestratorNotFoundError,
)

MODULE = "swo_aws_extension.flows.steps.termination.cleanup"


@pytest.fixture
def cleanup_context_factory(terminate_context_factory):
    def factory(phase, **fulfillment_values):
        context = terminate_context_factory(termination_phase=phase, **fulfillment_values)
        context.termination_scenario = TerminationScenario.NOTICE_PERIOD_SIGNED
        return context

    return factory


@pytest.fixture
def mock_offboard(mocker):
    return mocker.patch(f"{MODULE}.offboard", autospec=True, return_value=["arn-1", "arn-2"])


@pytest.fixture
def mock_offboard_status(mocker):
    return mocker.patch(f"{MODULE}.check_onboard_status", autospec=True, return_value="succeeded")


@pytest.fixture
def mock_cleanup_update_order(mocker):
    return mocker.patch(
        f"{MODULE}.update_order",
        autospec=True,
        side_effect=lambda _client, order_id, **kwargs: {
            "id": order_id,
            "parameters": kwargs["parameters"],
        },
    )


def _saved_execution_arns(mock_update_order):
    return [
        get_offboard_execution_arn({"parameters": call.kwargs["parameters"]})
        for call in mock_update_order.call_args_list
    ]


def test_scripts_removal_saves_marker_then_executions(
    config,
    cleanup_context_factory,
    mock_offboard,
    mock_cleanup_update_order,
    mpt_client,
):
    context = cleanup_context_factory(TerminationPhaseEnum.REMOVE_CUSTOMER_SCRIPTS)
    step = RemoveCustomerScripts(config)

    with pytest.raises(ScheduleStepError):
        step.process(mpt_client, context)

    assert _saved_execution_arns(mock_cleanup_update_order) == [
        OFFBOARD_PENDING_MARKER,
        "arn-1,arn-2",
    ]


@pytest.mark.parametrize(
    ("offboard_error", "expected_saved_values"),
    [
        pytest.param(
            CloudOrchestratorHttpError(HTTPStatus.BAD_REQUEST, "bad request"),
            [OFFBOARD_PENDING_MARKER, ""],
            id="rejected_4xx_clears_marker",
        ),
        pytest.param(
            CloudOrchestratorNotFoundError("not found"),
            [OFFBOARD_PENDING_MARKER, ""],
            id="not_found_clears_marker",
        ),
        pytest.param(
            CloudOrchestratorHttpError(HTTPStatus.BAD_GATEWAY, "bad gateway"),
            [OFFBOARD_PENDING_MARKER],
            id="server_5xx_keeps_marker",
        ),
        pytest.param(
            requests.Timeout("timed out"),
            [OFFBOARD_PENDING_MARKER],
            id="timeout_keeps_marker",
        ),
        pytest.param(
            requests.ConnectionError("reset"),
            [OFFBOARD_PENDING_MARKER],
            id="connection_error_keeps_marker",
        ),
        pytest.param(
            CloudOrchestratorError("boom"),
            [OFFBOARD_PENDING_MARKER],
            id="other_error_keeps_marker",
        ),
    ],
)
def test_scripts_removal_offboard_error_handles_marker(
    config,
    cleanup_context_factory,
    mock_offboard,
    mock_cleanup_update_order,
    mpt_client,
    offboard_error,
    expected_saved_values,
):
    mock_offboard.side_effect = offboard_error
    context = cleanup_context_factory(TerminationPhaseEnum.REMOVE_CUSTOMER_SCRIPTS)
    step = RemoveCustomerScripts(config)

    with pytest.raises(UnexpectedStopError):
        step.process(mpt_client, context)

    assert _saved_execution_arns(mock_cleanup_update_order) == expected_saved_values


def test_scripts_removal_stops_on_pending_marker(
    config, cleanup_context_factory, mock_offboard, mock_cleanup_update_order, mpt_client
):
    context = cleanup_context_factory(
        TerminationPhaseEnum.REMOVE_CUSTOMER_SCRIPTS,
        offboard_execution_arn=OFFBOARD_PENDING_MARKER,
    )
    step = RemoveCustomerScripts(config)

    with pytest.raises(UnexpectedStopError) as error:
        step.process(mpt_client, context)

    assert (error.value.title, mock_offboard.call_count, mock_cleanup_update_order.call_count) == (
        "Customer offboarding not confirmed",
        0,
        0,
    )


def test_scripts_removal_continues_without_execution(
    config, cleanup_context_factory, mock_offboard, mock_cleanup_update_order, mpt_client
):
    context = cleanup_context_factory(TerminationPhaseEnum.REMOVE_CUSTOMER_SCRIPTS)
    mock_offboard.return_value = []
    step = RemoveCustomerScripts(config)

    step.process(mpt_client, context)  # act

    assert not get_offboard_execution_arn(context.order)


@pytest.mark.parametrize(
    ("statuses", "expected_error"),
    [
        (["succeeded", "running"], ScheduleStepError),
        (["succeeded", "failed"], UnexpectedStopError),
    ],
)
def test_scripts_removal_checks_stored_offboarding(
    config,
    cleanup_context_factory,
    mock_offboard,
    mock_offboard_status,
    mpt_client,
    statuses,
    expected_error,
):
    context = cleanup_context_factory(
        TerminationPhaseEnum.REMOVE_CUSTOMER_SCRIPTS, offboard_execution_arn="arn-1,arn-2"
    )
    mock_offboard_status.side_effect = statuses
    step = RemoveCustomerScripts(config)

    with pytest.raises(expected_error):
        step.process(mpt_client, context)

    mock_offboard.assert_not_called()


def test_scripts_removal_finishes_when_offboarding_succeeded(
    config, cleanup_context_factory, mock_offboard, mock_offboard_status, mpt_client
):
    context = cleanup_context_factory(
        TerminationPhaseEnum.REMOVE_CUSTOMER_SCRIPTS, offboard_execution_arn="arn-1,arn-2"
    )
    step = RemoveCustomerScripts(config)

    result = step.process(mpt_client, context)

    assert result is None
    assert mock_offboard_status.call_count == 2


@pytest.mark.parametrize(
    ("failing_call", "stored_execution_arn"),
    [("offboard", ""), ("check_onboard_status", "arn-1")],
)
def test_scripts_removal_stops_on_cloud_orchestrator_error(
    config,
    cleanup_context_factory,
    mocker,
    mock_cleanup_update_order,
    mpt_client,
    failing_call,
    stored_execution_arn,
):
    mocker.patch(f"{MODULE}.{failing_call}", side_effect=CloudOrchestratorError("boom"))
    context = cleanup_context_factory(
        TerminationPhaseEnum.REMOVE_CUSTOMER_SCRIPTS, offboard_execution_arn=stored_execution_arn
    )
    step = RemoveCustomerScripts(config)

    with pytest.raises(UnexpectedStopError):
        step.process(mpt_client, context)


def test_partner_central_removal_deletes_relationship(
    config, cleanup_context_factory, mock_aws_apn_client, mpt_client
):
    context = cleanup_context_factory(TerminationPhaseEnum.REMOVE_PARTNER_CENTRAL_CUSTOMER)
    mock_aws_apn_client.get_program_management_id_by_account.return_value = "pma-1"
    step = RemovePartnerCentralCustomer(config)

    step.process(mpt_client, context)  # act

    mock_aws_apn_client.delete_relationship_in_partner_central.assert_called_once_with(
        "pma-1", "rel-123456"
    )


def test_partner_central_removal_without_relationship(
    config, cleanup_context_factory, mock_aws_apn_client, mpt_client
):
    context = cleanup_context_factory(
        TerminationPhaseEnum.REMOVE_PARTNER_CENTRAL_CUSTOMER, relationship_id=""
    )
    step = RemovePartnerCentralCustomer(config)

    step.process(mpt_client, context)  # act

    mock_aws_apn_client.delete_relationship_in_partner_central.assert_not_called()


def test_partner_central_removal_stops_on_aws_error(
    config, cleanup_context_factory, mock_aws_apn_client, mpt_client
):
    context = cleanup_context_factory(TerminationPhaseEnum.REMOVE_PARTNER_CENTRAL_CUSTOMER)
    mock_aws_apn_client.delete_relationship_in_partner_central.side_effect = AWSError("boom")
    step = RemovePartnerCentralCustomer(config)

    with pytest.raises(UnexpectedStopError):
        step.process(mpt_client, context)


def test_billing_group_removal_deletes_group(
    config, cleanup_context_factory, mock_aws_client, mpt_client
):
    context = cleanup_context_factory(
        TerminationPhaseEnum.REMOVE_BILLING_GROUP, billing_group_arn="arn:bg"
    )
    step = RemoveBillingGroup(config)

    step.process(mpt_client, context)  # act

    mock_aws_client.delete_billing_group.assert_called_once_with("arn:bg")


def test_billing_group_removal_without_group(
    config, cleanup_context_factory, mock_aws_client, mpt_client
):
    context = cleanup_context_factory(TerminationPhaseEnum.REMOVE_BILLING_GROUP)
    step = RemoveBillingGroup(config)

    step.process(mpt_client, context)  # act

    mock_aws_client.delete_billing_group.assert_not_called()


def test_billing_group_removal_stops_on_aws_error(
    config, cleanup_context_factory, mock_aws_client, mpt_client
):
    context = cleanup_context_factory(
        TerminationPhaseEnum.REMOVE_BILLING_GROUP, billing_group_arn="arn:bg"
    )
    mock_aws_client.delete_billing_group.side_effect = AWSError("boom")
    step = RemoveBillingGroup(config)

    with pytest.raises(UnexpectedStopError):
        step.process(mpt_client, context)
