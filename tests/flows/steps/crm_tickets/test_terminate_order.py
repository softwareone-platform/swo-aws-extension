import pytest
from freezegun import freeze_time
from mpt_extension_sdk.mpt_http.wrap_http_error import MPTError

from swo_aws_extension.constants import TerminationScenarioEnum
from swo_aws_extension.flows.order import PurchaseContext
from swo_aws_extension.flows.steps.crm_tickets.terminate_order import (
    CRMTicketTerminateOrder,
    get_withdrawal_text,
)
from swo_aws_extension.flows.steps.errors import SkipStepError, UnexpectedStopError
from swo_aws_extension.parameters import get_crm_terminate_order_ticket_id


@pytest.fixture
def build_context(order_factory, fulfillment_parameters_factory, buyer):
    def factory(
        crm_terminate_order_ticket_id="",
        relationship_end_date="2026-10-31T23:59:59.999000+00:00",
    ):
        order = order_factory(
            fulfillment_parameters=fulfillment_parameters_factory(
                crm_terminate_order_ticket_id=crm_terminate_order_ticket_id,
                relationship_end_date=relationship_end_date,
            )
        )
        context = PurchaseContext.from_order_data(order)
        context.buyer = buyer
        return context

    return factory


@pytest.fixture
def mock_base_update_order(mocker):
    return mocker.patch(
        "swo_aws_extension.flows.steps.crm_tickets.base.update_order",
        autospec=True,
        side_effect=lambda _client, _order_id, **kwargs: {"parameters": kwargs["parameters"]},
    )


@pytest.mark.parametrize(
    ("parameter_values", "match"),
    [
        ({"crm_terminate_order_ticket_id": "TICKET-123"}, "already created"),
        ({"relationship_end_date": ""}, "no relationship end date"),
    ],
)
def test_pre_step_skips(build_context, config, parameter_values, match):
    context = build_context(**parameter_values)

    with pytest.raises(SkipStepError, match=match):
        CRMTicketTerminateOrder(config).pre_step(context)


def test_pre_step_proceeds_when_no_ticket(build_context, config):
    context = build_context()

    result = CRMTicketTerminateOrder(config).pre_step(context)

    assert result is None


@freeze_time("2026-07-15 10:00:00")
def test_process_creates_cob_ticket(
    build_context, config, mpt_client, mock_crm_client, mock_base_update_order
):
    context = build_context()
    context.termination_scenario = TerminationScenarioEnum.NOTICE_PERIOD
    mock_crm_client.return_value.create_service_request.return_value = {"id": "TICKET-456"}

    CRMTicketTerminateOrder(config).process(mpt_client, context)  # act

    create_service_request = mock_crm_client.return_value.create_service_request
    service_request = create_service_request.call_args.args[1]
    assert (
        get_crm_terminate_order_ticket_id(context.order),
        service_request.title,
        "Dear COB Team" in service_request.summary,
        "Billing transfer end date:</b> 2026-10-31 23:59:59.999" in service_request.summary,
        "Withdrawal:</b> Requested by this order on 2026-07-15 10:00:00" in service_request.summary,
        f"Agreement:</b> {context.agreement['id']}" in service_request.summary,
        "minimum notice period" in service_request.summary,
    ) == (
        "TICKET-456",
        "AWS - Action Required : Agreement Termination",
        True,
        True,
        True,
        True,
        True,
    )


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        (TerminationScenarioEnum.NO_COMMITMENT, "Requested by this order on 2026-07-15 10:00:00"),
        (
            TerminationScenarioEnum.END_DATE_ALREADY_SCHEDULED,
            "Not requested by this order. The billing transfer already had an end date.",
        ),
        (None, "Not available"),
    ],
)
@freeze_time("2026-07-15 10:00:00")
def test_get_withdrawal_text(scenario, expected):
    result = get_withdrawal_text(scenario)

    assert result == expected


def test_process_without_ticket_id_stops(
    build_context, config, mpt_client, mock_crm_client, mock_base_update_order
):
    context = build_context()
    mock_crm_client.return_value.create_service_request.return_value = {}

    with pytest.raises(UnexpectedStopError):
        CRMTicketTerminateOrder(config).process(mpt_client, context)

    assert (get_crm_terminate_order_ticket_id(context.order), mock_base_update_order.called) == (
        "",
        False,
    )


def test_process_stores_ticket_id_at_once(
    build_context, config, mpt_client, mock_crm_client, mock_base_update_order
):
    context = build_context()
    mock_crm_client.return_value.create_service_request.return_value = {"id": "TICKET-456"}

    CRMTicketTerminateOrder(config).process(mpt_client, context)  # act

    stored_order = {"parameters": mock_base_update_order.call_args.kwargs["parameters"]}
    assert (
        mock_base_update_order.call_count,
        get_crm_terminate_order_ticket_id(stored_order),
    ) == (1, "TICKET-456")


def test_process_save_error_reports_ticket_id(
    build_context, config, mpt_client, mock_crm_client, mock_base_update_order
):
    context = build_context()
    mock_crm_client.return_value.create_service_request.return_value = {"id": "TICKET-456"}
    mock_base_update_order.side_effect = MPTError("boom")

    with pytest.raises(UnexpectedStopError) as error:
        CRMTicketTerminateOrder(config).process(mpt_client, context)

    assert "TICKET-456" in error.value.message


def test_call_with_stored_ticket_skips_creation(
    mocker, build_context, config, mpt_client, mock_crm_client, mock_base_update_order
):
    context = build_context(crm_terminate_order_ticket_id="TICKET-123")
    next_step = mocker.MagicMock()

    CRMTicketTerminateOrder(config)(mpt_client, context, next_step)  # act

    assert (
        mock_crm_client.return_value.create_service_request.called,
        mock_base_update_order.called,
        next_step.call_count,
    ) == (False, False, 1)


def test_process_uses_configured_ticket_values(
    build_context, config, mpt_client, mock_crm_client, mock_base_update_order, settings
):
    settings.EXTENSION_CONFIG = {
        **settings.EXTENSION_CONFIG,
        "CRM_COB_TICKET_TITLE": "COB title",
        "CRM_COB_SERVICE_TYPE": "COBServiceType",
        "CRM_COB_SUB_SERVICE": "COB sub service",
    }
    context = build_context()
    mock_crm_client.return_value.create_service_request.return_value = {"id": "TICKET-456"}

    CRMTicketTerminateOrder(config).process(mpt_client, context)  # act

    create_service_request = mock_crm_client.return_value.create_service_request
    service_request = create_service_request.call_args.args[1]
    assert (service_request.title, service_request.service_type, service_request.sub_service) == (
        "COB title",
        "COBServiceType",
        "COB sub service",
    )


def test_process_without_end_date_and_scenario(
    build_context, config, mpt_client, mock_crm_client, mock_base_update_order
):
    context = build_context(relationship_end_date="")
    mock_crm_client.return_value.create_service_request.return_value = {"id": "TICKET-456"}

    CRMTicketTerminateOrder(config).process(mpt_client, context)  # act

    create_service_request = mock_crm_client.return_value.create_service_request
    summary = create_service_request.call_args.args[1].summary
    assert (
        "Billing transfer end date:</b> Not available" in summary,
        "Withdrawal:</b> Not available" in summary,
        "scheduled the end date in an earlier run" in summary,
    ) == (True, True, True)


def test_call_creates_ticket_and_saves_once(
    mocker, build_context, config, mpt_client, mock_crm_client, mock_base_update_order
):
    context = build_context()
    mock_crm_client.return_value.create_service_request.return_value = {"id": "TICKET-456"}
    next_step = mocker.MagicMock()

    CRMTicketTerminateOrder(config)(mpt_client, context, next_step)  # act

    assert (
        mock_crm_client.return_value.create_service_request.call_count,
        mock_base_update_order.call_count,
        next_step.call_count,
    ) == (1, 1, 1)
