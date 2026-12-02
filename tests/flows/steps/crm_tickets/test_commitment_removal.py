import datetime as dt

import pytest
from mpt_extension_sdk.mpt_http.wrap_http_error import MPTError

from swo_aws_extension.aws.models import ChannelHandshakeServicePeriod
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.crm_tickets.commitment_removal import (
    request_commitment_removal,
)
from swo_aws_extension.flows.steps.errors import UnexpectedStopError
from swo_aws_extension.parameters import get_crm_commitment_ticket_id

SERVICE_PERIOD = ChannelHandshakeServicePeriod(
    period_type="FIXED_COMMITMENT_PERIOD",
    end_date=dt.datetime.fromisoformat("2026-01-01T00:00:00+00:00"),
    handshake_id="hs-fixed",
    status="ACCEPTED",
)


@pytest.fixture
def mock_update_order(mocker):
    return mocker.patch(
        "swo_aws_extension.flows.steps.crm_tickets.commitment_removal.update_order",
        autospec=True,
        side_effect=lambda _client, _order_id, **kwargs: {"parameters": kwargs["parameters"]},
    )


@pytest.fixture
def build_context(order_factory, fulfillment_parameters_factory):
    def factory(fulfillment_parameters=None, crm_commitment_ticket_id=""):
        order = order_factory(
            fulfillment_parameters=fulfillment_parameters
            or fulfillment_parameters_factory(crm_commitment_ticket_id=crm_commitment_ticket_id)
        )
        return InitialAWSContext.from_order_data(order)

    return factory


def test_creates_ticket_and_stores_id(
    build_context, config, mpt_client, mock_crm_client, mock_update_order
):
    context = build_context()
    mock_crm_client.return_value.create_service_request.return_value = {"id": "CS0001"}

    request_commitment_removal(mpt_client, config, context, SERVICE_PERIOD)  # act

    create_service_request = mock_crm_client.return_value.create_service_request
    summary = create_service_request.call_args.args[1].summary
    assert (
        get_crm_commitment_ticket_id(context.order),
        mock_update_order.call_count,
        "Commitment end date: <b>2026-01-01 00:00:00</b>" in summary,
        "hs-fixed" in summary,
    ) == ("CS0001", 1, True, True)


def test_skips_when_ticket_stored(build_context, config, mpt_client, mock_crm_client):
    context = build_context(crm_commitment_ticket_id="CS0001")

    request_commitment_removal(mpt_client, config, context, SERVICE_PERIOD)  # act

    mock_crm_client.return_value.create_service_request.assert_not_called()


def test_without_ticket_id_stops(
    build_context, config, mpt_client, mock_crm_client, mock_update_order
):
    context = build_context()
    mock_crm_client.return_value.create_service_request.return_value = {}

    with pytest.raises(UnexpectedStopError):
        request_commitment_removal(mpt_client, config, context, SERVICE_PERIOD)

    mock_update_order.assert_not_called()


def test_save_error_reports_ticket_id(
    build_context, config, mpt_client, mock_crm_client, mock_update_order
):
    context = build_context()
    mock_crm_client.return_value.create_service_request.return_value = {"id": "CS0001"}
    mock_update_order.side_effect = MPTError("boom")

    with pytest.raises(UnexpectedStopError) as error:
        request_commitment_removal(mpt_client, config, context, SERVICE_PERIOD)

    assert "CS0001" in error.value.message


def test_without_parameter_stops(
    build_context, config, mpt_client, mock_crm_client, fulfillment_parameters_factory
):
    without_ticket_parameter = [
        parameter
        for parameter in fulfillment_parameters_factory()
        if parameter["externalId"] != "crmCommitmentTicketId"
    ]
    context = build_context(fulfillment_parameters=without_ticket_parameter)

    with pytest.raises(UnexpectedStopError):
        request_commitment_removal(mpt_client, config, context, SERVICE_PERIOD)

    mock_crm_client.return_value.create_service_request.assert_not_called()
