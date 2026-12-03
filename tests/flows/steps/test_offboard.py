from http import HTTPStatus

import pytest
from mpt_extension_sdk.mpt_http.wrap_http_error import MPTError

from swo_aws_extension.aws.errors import AWSError
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.errors import ScheduleStepError, UnexpectedStopError
from swo_aws_extension.flows.steps.offboard import (
    DeleteBillingGroup,
    DeletePartnerCentralRelationship,
    OffboardCustomer,
)
from swo_aws_extension.parameters import get_offboard_execution_arn
from swo_aws_extension.swo.cloud_orchestrator.errors import CloudOrchestratorHttpError

MODULE = "swo_aws_extension.flows.steps.offboard"


@pytest.fixture
def mock_update_order(mocker):
    return mocker.patch(
        f"{MODULE}.update_order",
        autospec=True,
        side_effect=lambda _client, _order_id, **kwargs: {"parameters": kwargs["parameters"]},
    )


@pytest.fixture
def mock_offboard(mocker):
    return mocker.patch(f"{MODULE}.offboard", autospec=True)


@pytest.fixture
def mock_check_status(mocker):
    return mocker.patch(f"{MODULE}.check_onboard_status", autospec=True)


@pytest.fixture
def build_context(
    order_factory, fulfillment_parameters_factory, mock_aws_client, mock_aws_apn_client
):
    def factory(fulfillment_parameters=None, **parameter_values):
        order = order_factory(
            fulfillment_parameters=fulfillment_parameters
            or fulfillment_parameters_factory(**parameter_values)
        )
        context = InitialAWSContext.from_order_data(order)
        context.aws_client = mock_aws_client
        context.aws_apn_client = mock_aws_apn_client
        return context

    return factory


def test_offboard_starts_and_waits(
    build_context, config, mpt_client, mock_offboard, mock_update_order
):
    context = build_context()
    mock_offboard.return_value = ["arn:1", "arn:2"]

    with pytest.raises(ScheduleStepError):
        OffboardCustomer(config).process(mpt_client, context)

    assert get_offboard_execution_arn(context.order) == "arn:1,arn:2"


def test_offboard_without_parameter_stops(
    build_context, config, mpt_client, mock_offboard, fulfillment_parameters_factory
):
    without_arn_parameter = [
        parameter
        for parameter in fulfillment_parameters_factory()
        if parameter["externalId"] != "offboardExecutionArn"
    ]
    context = build_context(fulfillment_parameters=without_arn_parameter)

    with pytest.raises(UnexpectedStopError):
        OffboardCustomer(config).process(mpt_client, context)

    mock_offboard.assert_not_called()


@pytest.mark.parametrize(
    "side_effect",
    [CloudOrchestratorHttpError(HTTPStatus.BAD_REQUEST, "Bad request"), [[]]],
)
def test_offboard_start_errors_stop(build_context, config, mpt_client, mock_offboard, side_effect):
    context = build_context()
    mock_offboard.side_effect = side_effect

    with pytest.raises(UnexpectedStopError):
        OffboardCustomer(config).process(mpt_client, context)


def test_offboard_completed(build_context, config, mpt_client, mock_check_status):
    context = build_context(offboard_execution_arn="arn:1,arn:2")
    mock_check_status.return_value = "succeeded"

    result = OffboardCustomer(config).process(mpt_client, context)

    assert (result, mock_check_status.call_count) == (None, 2)


@pytest.mark.parametrize(
    "statuses",
    [["running", "running"], ["failed", "pending"], ["succeeded", "running"]],
)
def test_offboard_in_progress_waits_and_keeps_arns(
    build_context, config, mpt_client, mock_check_status, mock_update_order, statuses
):
    context = build_context(offboard_execution_arn="arn:1,arn:2")
    mock_check_status.side_effect = statuses

    with pytest.raises(ScheduleStepError):
        OffboardCustomer(config).process(mpt_client, context)

    assert (get_offboard_execution_arn(context.order), mock_update_order.called) == (
        "arn:1,arn:2",
        False,
    )


@pytest.mark.parametrize(
    "statuses",
    [["failed", "succeeded"], ["timed_out", "succeeded"], ["", "succeeded"]],
)
def test_offboard_ended_without_success_clears_arns(
    build_context, config, mpt_client, mock_check_status, mock_update_order, statuses
):
    context = build_context(offboard_execution_arn="arn:1,arn:2")
    mock_check_status.side_effect = statuses

    with pytest.raises(UnexpectedStopError):
        OffboardCustomer(config).process(mpt_client, context)

    assert not get_offboard_execution_arn(context.order)


def test_offboard_save_error_reports_arns(
    build_context, config, mpt_client, mock_offboard, mock_update_order
):
    context = build_context()
    mock_offboard.return_value = ["arn:1"]
    mock_update_order.side_effect = MPTError("boom")

    with pytest.raises(UnexpectedStopError) as error:
        OffboardCustomer(config).process(mpt_client, context)

    assert "offboardExecutionArn 'arn:1'" in error.value.message


def test_offboard_status_error_stops(build_context, config, mpt_client, mock_check_status):
    context = build_context(offboard_execution_arn="arn:1")
    mock_check_status.side_effect = CloudOrchestratorHttpError(
        HTTPStatus.INTERNAL_SERVER_ERROR, "Internal Server Error"
    )

    with pytest.raises(UnexpectedStopError):
        OffboardCustomer(config).process(mpt_client, context)


@pytest.mark.parametrize("is_found", [True, False])
def test_delete_relationship(build_context, config, mpt_client, mock_aws_apn_client, is_found):
    context = build_context(relationship_id="rel-1")
    mock_aws_apn_client.get_program_management_id_by_account.return_value = "pma-1"
    mock_aws_apn_client.delete_relationship_in_partner_central.return_value = is_found

    DeletePartnerCentralRelationship(config).process(mpt_client, context)  # act

    mock_aws_apn_client.delete_relationship_in_partner_central.assert_called_once_with(
        "pma-1", "rel-1"
    )


def test_delete_relationship_without_relationship(
    build_context, config, mpt_client, mock_aws_apn_client
):
    context = build_context(relationship_id="")

    DeletePartnerCentralRelationship(config).process(mpt_client, context)  # act

    mock_aws_apn_client.delete_relationship_in_partner_central.assert_not_called()


def test_delete_relationship_without_pma_stops(
    build_context, config, mpt_client, mock_aws_apn_client
):
    context = build_context(relationship_id="rel-1")
    mock_aws_apn_client.get_program_management_id_by_account.return_value = ""

    with pytest.raises(UnexpectedStopError):
        DeletePartnerCentralRelationship(config).process(mpt_client, context)


def test_delete_relationship_error_stops(build_context, config, mpt_client, mock_aws_apn_client):
    context = build_context(relationship_id="rel-1")
    mock_aws_apn_client.get_program_management_id_by_account.return_value = "pma-1"
    mock_aws_apn_client.delete_relationship_in_partner_central.side_effect = AWSError("denied")

    with pytest.raises(UnexpectedStopError):
        DeletePartnerCentralRelationship(config).process(mpt_client, context)


@pytest.mark.parametrize("is_listed", [True, False])
def test_delete_billing_group(build_context, config, mpt_client, mock_aws_client, is_listed):
    context = build_context(billing_group_arn="arn:bg")
    mock_aws_client.delete_billing_group.return_value = is_listed

    DeleteBillingGroup(config).process(mpt_client, context)  # act

    mock_aws_client.delete_billing_group.assert_called_once_with("arn:bg")


def test_delete_billing_group_without_arn(build_context, config, mpt_client, mock_aws_client):
    context = build_context(billing_group_arn="")

    DeleteBillingGroup(config).process(mpt_client, context)  # act

    mock_aws_client.delete_billing_group.assert_not_called()


def test_delete_billing_group_error_stops(build_context, config, mpt_client, mock_aws_client):
    context = build_context(billing_group_arn="arn:bg")
    mock_aws_client.delete_billing_group.side_effect = AWSError("denied")

    with pytest.raises(UnexpectedStopError):
        DeleteBillingGroup(config).process(mpt_client, context)


def test_cleanup_step_continues_without_saving(
    mocker, build_context, config, mpt_client, mock_aws_client, mock_update_order
):
    context = build_context(billing_group_arn="arn:bg")
    mock_base_update_order = mocker.patch(
        "swo_aws_extension.flows.steps.base.update_order", autospec=True
    )
    next_step = mocker.MagicMock()

    DeleteBillingGroup(config)(mpt_client, context, next_step)  # act

    assert (
        next_step.call_count,
        mock_update_order.called,
        mock_base_update_order.called,
    ) == (1, False, False)
