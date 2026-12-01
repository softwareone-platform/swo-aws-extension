import copy
import datetime as dt
from types import MappingProxyType

import pytest
from freezegun import freeze_time

from swo_aws_extension.aws.client import AWSClient
from swo_aws_extension.constants import (
    ChannelHandshakeStatusEnum,
    OrderProcessingTemplateEnum,
    ResponsibilityTransferStatus,
    TerminationPhaseEnum,
    TerminationScenario,
)
from swo_aws_extension.flows.fulfillment.pipelines import pipeline_error_handler
from swo_aws_extension.flows.fulfillment.termination_pipeline import terminate_by_scenario
from swo_aws_extension.flows.order import TerminateContext
from swo_aws_extension.flows.steps.termination.linked_subscriptions import TERMINATION_REASON
from swo_aws_extension.parameters import (
    get_relationship_end_date,
    get_termination_phase,
    get_termination_scenario,
)

MASTER_PAYER_ID = "225989344502"
DECEMBER_END = dt.datetime.fromisoformat("2026-12-31T23:59:59.999000+00:00")
JANUARY_END = dt.datetime.fromisoformat("2027-01-31T23:59:59.999000+00:00")
FEBRUARY_END = dt.datetime.fromisoformat("2027-02-28T23:59:59.999000+00:00")
MARCH_END = dt.datetime.fromisoformat("2027-03-31T23:59:59.999000+00:00")
MAY_END = dt.datetime.fromisoformat("2027-05-31T23:59:59.999000+00:00")
WAIT_CLEANUP = TerminationPhaseEnum.WAIT_CLEANUP_DATE
WAIT_RELEASE = TerminationPhaseEnum.WAIT_COMMITMENT_RELEASE
COMPLETE = TerminationPhaseEnum.COMPLETE_ORDER
OFFBOARDING = TerminationPhaseEnum.REMOVE_CUSTOMER_SCRIPTS
CLEANUP_MODULE = "swo_aws_extension.flows.steps.termination.cleanup"
LINKED_MODULE = "swo_aws_extension.flows.steps.termination.linked_subscriptions"


def _notice_handshake(status):
    return {
        "id": "ch-notice",
        "status": status.value,
        "detail": {
            "startServicePeriodHandshakeDetail": {"servicePeriodType": "MINIMUM_NOTICE_PERIOD"}
        },
    }


ACTIVE_COMMITMENT = MappingProxyType({
    "id": "ch-fixed",
    "status": ChannelHandshakeStatusEnum.ACCEPTED.value,
    "detail": {
        "startServicePeriodHandshakeDetail": {
            "servicePeriodType": "FIXED_COMMITMENT_PERIOD",
            "endDate": dt.datetime.fromisoformat("2027-06-30T23:59:59+00:00"),
        }
    },
})


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        """Accept every request."""

    def json(self):
        return copy.deepcopy(self._payload)


class FakeMPTClient:
    """MPT client that keeps the order parameters between polls."""

    def __init__(self, order):
        self.order = copy.deepcopy(order)

    def put(self, _url, json):
        self.order["parameters"] = copy.deepcopy(json["parameters"])
        return FakeResponse(self.order)


class FakeAWS:
    """AWS state behind the mocked AWS client."""

    def __init__(self, mock_aws_client, transfer, handshakes):
        self.transfer = transfer
        self.handshakes = handshakes
        mock_aws_client.get_responsibility_transfer_details.side_effect = self._describe
        mock_aws_client.terminate_responsibility_transfer.side_effect = self._terminate
        mock_aws_client.get_channel_handshakes_by_resource.side_effect = lambda _relationship_id: (
            list(self.handshakes)
        )
        mock_aws_client.get_program_management_id_by_account.return_value = "pma-1"
        mock_aws_client.delete_relationship_in_partner_central.return_value = True
        mock_aws_client.delete_billing_group.return_value = {}

    def _describe(self, _transfer_id):
        return {"ResponsibilityTransfer": dict(self.transfer)}

    def _terminate(self, _transfer_id, end_timestamp):
        self.transfer["EndTimestamp"] = end_timestamp


@pytest.fixture
def mock_aws_client(mocker):
    mock_client = mocker.Mock(spec=AWSClient)
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.AWSClient",
        autospec=True,
        return_value=mock_client,
    )
    return mock_client


@pytest.fixture
def mock_ticket_manager(mocker):
    ticket_manager = mocker.patch(
        "swo_aws_extension.flows.steps.crm_tickets.base.TicketManager", autospec=True
    )
    ticket_manager.return_value.create_new_ticket.return_value = "CS-0001"
    return ticket_manager.return_value


@pytest.fixture
def mock_complete(mocker):
    return mocker.patch(
        "swo_aws_extension.flows.steps.termination.complete.switch_order_status_to_complete",
        autospec=True,
    )


@pytest.fixture
def mock_notify(mocker):
    return mocker.patch("swo_aws_extension.flows.steps.base.notify_one_time_error", autospec=True)


@pytest.fixture
def mock_offboard(mocker):
    mocker.patch(f"{CLEANUP_MODULE}.check_onboard_status", autospec=True, return_value="succeeded")
    return mocker.patch(f"{CLEANUP_MODULE}.offboard", autospec=True, return_value=["arn-off"])


@pytest.fixture
def mock_terminate_subscription(mocker):
    mocker.patch(
        f"{LINKED_MODULE}.get_agreement",
        autospec=True,
        return_value={
            "subscriptions": [
                {
                    "id": "SUB-MASTER",
                    "externalIds": {"vendor": MASTER_PAYER_ID},
                    "status": "Active",
                },
                {"id": "SUB-LINKED", "externalIds": {"vendor": "111111111111"}, "status": "Active"},
            ]
        },
    )
    return mocker.patch(f"{LINKED_MODULE}.terminate_subscription", autospec=True)


@pytest.fixture
def termination_order_factory(order_factory, fulfillment_parameters_factory, template_factory):
    def factory(**fulfillment_values):
        fulfillment_values.setdefault("phase", "completed")
        fulfillment_values.setdefault("relationship_id", "rel-123456")
        fulfillment_values.setdefault("channel_handshake_id", "ch-notice")
        fulfillment_values.setdefault("billing_group_arn", "arn:bg")
        return order_factory(
            order_type="Termination",
            fulfillment_parameters=fulfillment_parameters_factory(**fulfillment_values),
            subscriptions=[{"externalIds": {"vendor": MASTER_PAYER_ID}, "status": "Terminating"}],
            template=template_factory(name=OrderProcessingTemplateEnum.TERMINATE),
        )

    return factory


@pytest.fixture
def run_poll(
    mock_aws_client,
    mock_ticket_manager,
    mock_complete,
    mock_notify,
    mock_offboard,
    mock_terminate_subscription,
):
    def factory(mpt, at):
        with freeze_time(at):
            context = TerminateContext.from_order_data(copy.deepcopy(mpt.order))
            terminate_by_scenario.run(mpt, context, error_handler=pipeline_error_handler)
        return get_termination_phase(mpt.order)

    return factory


@pytest.fixture
def assert_cleanup_done(mock_aws_client, mock_offboard, mock_terminate_subscription, mock_complete):
    def factory():
        mock_offboard.assert_called_once()
        mock_aws_client.delete_relationship_in_partner_central.assert_called_once_with(
            "pma-1", "rel-123456"
        )
        mock_aws_client.delete_billing_group.assert_called_once_with("arn:bg")
        assert mock_terminate_subscription.call_args.args[1:] == (
            "SUB-LINKED",
            TERMINATION_REASON,
        )
        mock_complete.assert_called_once()

    return factory


def _state(mpt):
    return (
        get_termination_scenario(mpt.order),
        get_relationship_end_date(mpt.order),
    )


def _active_transfer():
    return {"Status": ResponsibilityTransferStatus.ACCEPTED.value}


@pytest.mark.parametrize(
    ("notice_status", "expected_scenario", "expected_end", "release_polls"),
    [
        (
            ChannelHandshakeStatusEnum.ACCEPTED,
            TerminationScenario.NOTICE_PERIOD_SIGNED,
            MAY_END,
            ("2027-05-30T10:00:00Z", "2027-05-31T08:00:00Z", "2027-05-31T09:00:00Z"),
        ),
        (
            ChannelHandshakeStatusEnum.PENDING,
            TerminationScenario.NOTICE_PERIOD_NOT_SIGNED,
            FEBRUARY_END,
            ("2027-02-27T10:00:00Z", "2027-02-28T08:00:00Z", "2027-02-28T09:00:00Z"),
        ),
    ],
)
def test_scenario1_fixed_commitment(
    termination_order_factory,
    run_poll,
    mock_aws_client,
    assert_cleanup_done,
    mock_notify,
    notice_status,
    expected_scenario,
    expected_end,
    release_polls,
):
    aws = FakeAWS(
        mock_aws_client,
        _active_transfer(),
        [ACTIVE_COMMITMENT, _notice_handshake(notice_status)],
    )
    mpt = FakeMPTClient(termination_order_factory())
    phases = [run_poll(mpt, "2026-12-01T10:00:00Z"), run_poll(mpt, "2027-01-10T10:00:00Z")]
    aws.handshakes = [_notice_handshake(notice_status)]

    phases.extend([
        run_poll(mpt, "2027-02-10T10:00:00Z"),
        *(run_poll(mpt, poll_time) for poll_time in release_polls),
    ])  # act

    assert phases == [
        WAIT_RELEASE,
        WAIT_RELEASE,
        WAIT_CLEANUP,
        WAIT_CLEANUP,
        OFFBOARDING,
        COMPLETE,
    ]
    assert _state(mpt) == (expected_scenario, expected_end.isoformat())
    mock_aws_client.terminate_responsibility_transfer.assert_called_once_with(
        "rt-8lr3q6sn", end_timestamp=expected_end
    )
    assert_cleanup_done()
    mock_notify.assert_not_called()


def test_scenario2_no_commitment(
    termination_order_factory, run_poll, mock_aws_client, mock_ticket_manager
):
    FakeAWS(mock_aws_client, _active_transfer(), [])
    mpt = FakeMPTClient(termination_order_factory(relationship_id=""))

    phases = [
        run_poll(mpt, "2026-12-01T10:00:00Z"),
        run_poll(mpt, "2026-12-30T23:00:00Z"),
        run_poll(mpt, "2026-12-31T00:00:01Z"),
        run_poll(mpt, "2026-12-31T01:00:00Z"),
    ]  # act

    assert phases == [WAIT_CLEANUP, WAIT_CLEANUP, OFFBOARDING, COMPLETE]
    assert _state(mpt) == (TerminationScenario.NO_COMMITMENT, DECEMBER_END.isoformat())
    mock_aws_client.terminate_responsibility_transfer.assert_called_once_with(
        "rt-8lr3q6sn", end_timestamp=DECEMBER_END
    )
    mock_aws_client.get_channel_handshakes_by_resource.assert_not_called()
    mock_ticket_manager.create_new_ticket.assert_called_once()
    mock_aws_client.delete_relationship_in_partner_central.assert_not_called()


def test_scenario3_notice_period_signed(
    termination_order_factory, run_poll, mock_aws_client, mock_ticket_manager, assert_cleanup_done
):
    FakeAWS(
        mock_aws_client,
        _active_transfer(),
        [_notice_handshake(ChannelHandshakeStatusEnum.ACCEPTED)],
    )
    mpt = FakeMPTClient(termination_order_factory())

    phases = [
        run_poll(mpt, "2026-12-01T10:00:00Z"),
        run_poll(mpt, "2027-02-15T10:00:00Z"),
        run_poll(mpt, "2027-03-31T00:00:01Z"),
        run_poll(mpt, "2027-03-31T01:00:00Z"),
    ]  # act

    assert phases == [WAIT_CLEANUP, WAIT_CLEANUP, OFFBOARDING, COMPLETE]
    assert _state(mpt) == (TerminationScenario.NOTICE_PERIOD_SIGNED, MARCH_END.isoformat())
    mock_aws_client.terminate_responsibility_transfer.assert_called_once_with(
        "rt-8lr3q6sn", end_timestamp=MARCH_END
    )
    assert mock_aws_client.get_responsibility_transfer_details.call_count == 2
    mock_ticket_manager.create_new_ticket.assert_called_once()
    assert_cleanup_done()


def test_scenario4_notice_period_not_signed(
    termination_order_factory, run_poll, mock_aws_client, assert_cleanup_done
):
    FakeAWS(
        mock_aws_client,
        _active_transfer(),
        [_notice_handshake(ChannelHandshakeStatusEnum.PENDING)],
    )
    mpt = FakeMPTClient(termination_order_factory())

    phases = [
        run_poll(mpt, "2026-12-01T10:00:00Z"),
        run_poll(mpt, "2026-12-31T00:00:01Z"),
        run_poll(mpt, "2026-12-31T01:00:00Z"),
    ]  # act

    assert phases == [WAIT_CLEANUP, OFFBOARDING, COMPLETE]
    assert _state(mpt) == (TerminationScenario.NOTICE_PERIOD_NOT_SIGNED, DECEMBER_END.isoformat())
    mock_aws_client.terminate_responsibility_transfer.assert_called_once_with(
        "rt-8lr3q6sn", end_timestamp=DECEMBER_END
    )
    assert_cleanup_done()


def test_customer_withdrawal(
    termination_order_factory, run_poll, mock_aws_client, mock_ticket_manager, assert_cleanup_done
):
    aws = FakeAWS(
        mock_aws_client,
        {**_active_transfer(), "EndTimestamp": JANUARY_END},
        [_notice_handshake(ChannelHandshakeStatusEnum.ACCEPTED)],
    )
    mpt = FakeMPTClient(termination_order_factory())
    phases = [run_poll(mpt, "2026-12-01T10:00:00Z")]
    aws.transfer["EndTimestamp"] = FEBRUARY_END

    phases.extend([
        run_poll(mpt, "2027-01-31T10:00:00Z"),
        run_poll(mpt, "2027-02-28T00:00:01Z"),
        run_poll(mpt, "2027-02-28T01:00:00Z"),
    ])  # act

    assert phases == [WAIT_CLEANUP, WAIT_CLEANUP, OFFBOARDING, COMPLETE]
    assert _state(mpt) == (TerminationScenario.CUSTOMER_WITHDRAWAL, FEBRUARY_END.isoformat())
    mock_aws_client.terminate_responsibility_transfer.assert_not_called()
    mock_ticket_manager.create_new_ticket.assert_called_once()
    assert_cleanup_done()


def test_customer_withdrawal_cancelled_in_aws(
    termination_order_factory, run_poll, mock_aws_client, assert_cleanup_done
):
    aws = FakeAWS(
        mock_aws_client,
        {**_active_transfer(), "EndTimestamp": JANUARY_END},
        [_notice_handshake(ChannelHandshakeStatusEnum.ACCEPTED)],
    )
    mpt = FakeMPTClient(termination_order_factory())
    phases = [run_poll(mpt, "2026-12-01T10:00:00Z")]
    aws.transfer.pop("EndTimestamp")

    phases.extend([
        run_poll(mpt, "2026-12-10T10:00:00Z"),
        run_poll(mpt, "2027-03-31T00:00:01Z"),
        run_poll(mpt, "2027-03-31T01:00:00Z"),
    ])  # act

    assert phases == [WAIT_CLEANUP, WAIT_CLEANUP, OFFBOARDING, COMPLETE]
    assert _state(mpt) == (TerminationScenario.NOTICE_PERIOD_SIGNED, MARCH_END.isoformat())
    mock_aws_client.terminate_responsibility_transfer.assert_called_once_with(
        "rt-8lr3q6sn", end_timestamp=MARCH_END
    )
    assert_cleanup_done()


@pytest.mark.parametrize(
    ("responsibility_transfer_id", "transfer_status"),
    [("rt-8lr3q6sn", ResponsibilityTransferStatus.REQUESTED), ("", None)],
)
def test_no_active_transfer(
    termination_order_factory,
    run_poll,
    mock_aws_client,
    mock_ticket_manager,
    assert_cleanup_done,
    responsibility_transfer_id,
    transfer_status,
):
    FakeAWS(
        mock_aws_client,
        {"Status": transfer_status},
        [_notice_handshake(ChannelHandshakeStatusEnum.ACCEPTED)],
    )
    mpt = FakeMPTClient(
        termination_order_factory(responsibility_transfer_id=responsibility_transfer_id)
    )

    phases = [
        run_poll(mpt, "2026-12-01T10:00:00Z"),
        run_poll(mpt, "2026-12-01T11:00:00Z"),
    ]  # act

    assert phases == [OFFBOARDING, COMPLETE]
    assert _state(mpt) == (TerminationScenario.NO_ACTIVE_TRANSFER, "")
    mock_aws_client.terminate_responsibility_transfer.assert_not_called()
    mock_ticket_manager.create_new_ticket.assert_called_once()
    assert_cleanup_done()


def test_pipeline_steps():
    expected_step_classes = [
        "SetupContext",
        "ValidateTerminationOrder",
        "CheckTerminationParameters",
        "DetectTerminationScenario",
        "CRMTicketRemovalRequest",
        "WaitCommitmentRelease",
        "ScheduleTransferWithdrawal",
        "CRMTicketTermination",
        "WaitTerminationCleanupDate",
        "RemoveCustomerScripts",
        "RemovePartnerCentralCustomer",
        "RemoveBillingGroup",
        "TerminateLinkedAccountSubscriptions",
        "CompleteScenarioTermination",
    ]

    result = [step.__class__.__name__ for step in terminate_by_scenario.queue]

    assert result == expected_step_classes
