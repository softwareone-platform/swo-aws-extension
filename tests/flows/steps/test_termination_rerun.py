import datetime as dt
from types import MappingProxyType

import pytest
from freezegun import freeze_time
from mpt_extension_sdk.flows.pipeline import Pipeline

from swo_aws_extension.constants import (
    ChannelHandshakeStatusEnum,
    DeploymentStatusEnum,
    ResponsibilityTransferStatus,
    ServicePeriodTypeEnum,
)
from swo_aws_extension.flows.order import PurchaseContext
from swo_aws_extension.flows.steps.complete_order import CompleteTerminationOrder
from swo_aws_extension.flows.steps.crm_tickets.terminate_order import CRMTicketTerminateOrder
from swo_aws_extension.flows.steps.fixed_commitment import ProcessFixedCommitment
from swo_aws_extension.flows.steps.notice_period import ProcessNoticePeriod
from swo_aws_extension.flows.steps.offboard import (
    DeleteBillingGroup,
    DeletePartnerCentralRelationship,
    OffboardCustomer,
)
from swo_aws_extension.flows.steps.wait_terminate_responsibility_transfer import (
    WaitTerminateResponsibilityTransferStep,
)
from swo_aws_extension.parameters import (
    get_crm_commitment_ticket_id,
    get_crm_terminate_order_ticket_id,
    get_offboard_execution_arn,
    get_relationship_end_date,
)

TRANSFER_ID = "rt-8lr3q6sn"
PAST_END_DATE = "2025-05-31T23:59:59.999000+00:00"
EXECUTION_ARN = "arn:aws:states:execution:1"
UPDATE_ORDER_TARGETS = (
    "swo_aws_extension.flows.steps.fixed_commitment.update_order",
    "swo_aws_extension.flows.steps.notice_period.update_order",
    "swo_aws_extension.flows.steps.crm_tickets.base.update_order",
    "swo_aws_extension.flows.steps.crm_tickets.commitment_removal.update_order",
    "swo_aws_extension.flows.steps.offboard.update_order",
    "swo_aws_extension.flows.steps.base.update_order",
)
FIXED_COMMITMENT_HANDSHAKE = MappingProxyType({
    "id": "ch-123456",
    "status": ChannelHandshakeStatusEnum.ACCEPTED.value,
    "detail": {
        "startServicePeriodHandshakeDetail": {
            "servicePeriodType": ServicePeriodTypeEnum.FIXED_COMMITMENT_PERIOD.value,
            "endDate": dt.datetime.fromisoformat("2026-01-01T00:00:00+00:00"),
        }
    },
})


class OrderStore:
    """Keep the order that the steps save, as MPT does between runs."""

    def __init__(self) -> None:
        self.order: dict = {}

    def update_order(self, _client, _order_id, **kwargs) -> dict:
        """Store the saved parameters and return the stored order."""
        self.order = {**self.order, "parameters": kwargs["parameters"]}
        return self.order


class TerminationRunner:
    """Run the termination steps in two runs, each with a new context."""

    def __init__(self, config, mpt_client, buyer, aws_clients, order_store) -> None:
        self._mpt_client = mpt_client
        self._buyer = buyer
        self._aws_clients = aws_clients
        self._order_store = order_store
        self._pipeline = Pipeline(
            ProcessFixedCommitment(config),
            ProcessNoticePeriod(config),
            CRMTicketTerminateOrder(config),
            WaitTerminateResponsibilityTransferStep(config),
            OffboardCustomer(config),
            DeletePartnerCentralRelationship(config),
            DeleteBillingGroup(config),
            CompleteTerminationOrder(config),
        )

    def run_twice(self, order: dict, handshakes=()) -> dict:
        """Run the pipeline twice from the order and return the stored order."""
        self._order_store.order = order
        self._run_once(handshakes)
        self._run_once(handshakes)
        return self._order_store.order

    def _run_once(self, handshakes) -> None:
        context = PurchaseContext.from_order_data(dict(self._order_store.order))
        context.agreement = {"id": "AGR-1"}
        context.buyer = self._buyer
        context.aws_client = self._aws_clients[0]
        context.aws_apn_client = self._aws_clients[1]
        context.active_handshakes = [dict(handshake) for handshake in handshakes]
        self._pipeline.run(self._mpt_client, context)


@pytest.fixture
def mock_offboard(mocker):
    mocker.patch("swo_aws_extension.flows.steps.offboard.get_offboard_request", autospec=True)
    return mocker.patch(
        "swo_aws_extension.flows.steps.offboard.offboard",
        autospec=True,
        return_value=[EXECUTION_ARN],
    )


@pytest.fixture
def mock_check_status(mocker):
    return mocker.patch(
        "swo_aws_extension.flows.steps.offboard.check_onboard_status",
        autospec=True,
        return_value=DeploymentStatusEnum.RUNNING.value,
    )


@pytest.fixture
def mock_complete(mocker):
    return mocker.patch(
        "swo_aws_extension.flows.steps.complete_order.switch_order_status_to_complete",
        autospec=True,
    )


@pytest.fixture
def mock_crm_ticket(mock_crm_client):
    create_service_request = mock_crm_client.return_value.create_service_request
    create_service_request.return_value = {"id": "TICKET-1"}
    return create_service_request


@pytest.fixture
def order_store(mocker):
    store = OrderStore()
    for target in UPDATE_ORDER_TARGETS:
        mocker.patch(target, side_effect=store.update_order)
    mocker.patch("swo_aws_extension.flows.steps.base.notify_one_time_error", autospec=True)
    return store


@pytest.fixture
def runner(config, mpt_client, buyer, mock_aws_client, mock_aws_apn_client, order_store):
    mock_aws_client.get_responsibility_transfer_details.return_value = {
        "ResponsibilityTransfer": {
            "Id": TRANSFER_ID,
            "Status": ResponsibilityTransferStatus.ACCEPTED,
        }
    }
    mock_aws_apn_client.get_program_management_id_by_account.return_value = "pma-1"
    return TerminationRunner(
        config, mpt_client, buyer, (mock_aws_client, mock_aws_apn_client), order_store
    )


@pytest.fixture
def build_order(order_factory, fulfillment_parameters_factory):
    def factory(**parameter_values):
        order = order_factory(
            order_type="Termination",
            fulfillment_parameters=fulfillment_parameters_factory(
                responsibility_transfer_id=TRANSFER_ID,
                relationship_id="rel-1",
                billing_group_arn="arn:bg",
                **parameter_values,
            ),
        )
        order.pop("agreement", None)
        return order

    return factory


@freeze_time("2025-06-10 10:00:00")
def test_rerun_with_active_commitment_creates_one_ticket(  # noqa: WPS211
    runner, build_order, mock_aws_client, mock_crm_ticket, mock_offboard, mock_complete
):
    result = runner.run_twice(build_order(), handshakes=[FIXED_COMMITMENT_HANDSHAKE])

    assert (
        get_crm_commitment_ticket_id(result),
        mock_crm_ticket.call_count,
        mock_aws_client.terminate_responsibility_transfer.call_count,
        mock_offboard.call_count,
        mock_complete.call_count,
    ) == ("TICKET-1", 1, 0, 0, 0)


@freeze_time("2025-06-10 10:00:00")
def test_rerun_before_end_date_withdraws_and_tickets_once(  # noqa: WPS211
    runner, build_order, mock_aws_client, mock_crm_ticket, mock_offboard, mock_complete
):
    result = runner.run_twice(build_order())

    assert (
        get_relationship_end_date(result),
        get_crm_terminate_order_ticket_id(result),
        mock_aws_client.terminate_responsibility_transfer.call_count,
        mock_crm_ticket.call_count,
        mock_offboard.call_count,
        mock_complete.call_count,
    ) == ("2025-06-30T23:59:59.999000+00:00", "TICKET-1", 1, 1, 0, 0)


@freeze_time("2025-06-10 10:00:00")
def test_rerun_after_end_date_offboards_once(  # noqa: WPS211
    runner,
    build_order,
    mock_aws_client,
    mock_crm_ticket,
    mock_offboard,
    mock_check_status,
    mock_complete,
):
    order = build_order(
        relationship_end_date=PAST_END_DATE, crm_terminate_order_ticket_id="TICKET-1"
    )

    result = runner.run_twice(order)

    assert (
        get_offboard_execution_arn(result),
        mock_aws_client.terminate_responsibility_transfer.call_count,
        mock_crm_ticket.call_count,
        mock_offboard.call_count,
        mock_check_status.call_count,
        mock_complete.call_count,
    ) == (EXECUTION_ARN, 0, 0, 1, 1, 0)


@freeze_time("2025-06-10 10:00:00")
def test_rerun_after_offboard_success_completes(  # noqa: WPS211
    runner,
    build_order,
    mock_aws_client,
    mock_aws_apn_client,
    mock_crm_ticket,
    mock_offboard,
    mock_check_status,
    mock_complete,
):
    mock_check_status.return_value = DeploymentStatusEnum.SUCCEEDED.value
    order = build_order(
        relationship_end_date=PAST_END_DATE,
        crm_terminate_order_ticket_id="TICKET-1",
        offboard_execution_arn=EXECUTION_ARN,
    )

    runner.run_twice(order)  # act

    assert (
        mock_aws_client.terminate_responsibility_transfer.call_count,
        mock_crm_ticket.call_count,
        mock_offboard.call_count,
        mock_aws_apn_client.delete_relationship_in_partner_central.call_count,
        mock_aws_client.delete_billing_group.call_count,
        mock_complete.call_count,
    ) == (0, 0, 0, 2, 2, 2)


@freeze_time("2025-06-10 10:00:00")
def test_rerun_transfer_not_accepted_offboards_once(  # noqa: WPS211
    runner,
    build_order,
    mock_aws_client,
    mock_crm_ticket,
    mock_offboard,
    mock_check_status,
    mock_complete,
):
    mock_aws_client.get_responsibility_transfer_details.return_value = {
        "ResponsibilityTransfer": {
            "Id": TRANSFER_ID,
            "Status": ResponsibilityTransferStatus.DECLINED,
        }
    }

    result = runner.run_twice(build_order())

    assert (
        get_relationship_end_date(result),
        get_offboard_execution_arn(result),
        mock_aws_client.get_responsibility_transfer_details.call_count,
        mock_aws_client.terminate_responsibility_transfer.call_count,
        mock_crm_ticket.call_count,
        mock_offboard.call_count,
        mock_check_status.call_count,
        mock_complete.call_count,
    ) == ("", EXECUTION_ARN, 1, 0, 0, 1, 1, 0)
