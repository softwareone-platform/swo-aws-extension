import datetime as dt

import pytest
from freezegun import freeze_time

from swo_aws_extension.constants import (
    ChannelHandshakeStatusEnum,
    ResponsibilityTransferStatus,
    ServicePeriodTypeEnum,
    TerminationScenarioEnum,
)
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.errors import (
    ScheduleStepError,
    SkipStepError,
    UnexpectedStopError,
)
from swo_aws_extension.flows.steps.fixed_commitment import ProcessFixedCommitment
from swo_aws_extension.parameters import get_relationship_end_date

TRANSFER_ID = "rt-8lr3q6sn"
COMMITMENT_END = dt.datetime.fromisoformat("2026-01-01T00:00:00+00:00")
EXPIRED_COMMITMENT_END = dt.datetime.fromisoformat("2025-01-01T00:00:00+00:00")
SCHEDULED_END = dt.datetime.fromisoformat("2025-08-31T23:59:59+00:00")


def _build_handshake(service_period_type, end_date=None):
    detail = {"servicePeriodType": service_period_type.value, "minimumNoticeDays": "90"}
    if end_date:
        detail["endDate"] = end_date
    return {
        "id": "ch-123456",
        "status": ChannelHandshakeStatusEnum.ACCEPTED.value,
        "detail": {"startServicePeriodHandshakeDetail": detail},
    }


@pytest.fixture
def mock_update_order(mocker):
    return mocker.patch(
        "swo_aws_extension.flows.steps.fixed_commitment.update_order",
        autospec=True,
        side_effect=lambda _client, _order_id, **kwargs: {"parameters": kwargs["parameters"]},
    )


@pytest.fixture
def mock_request_commitment_removal(mocker):
    return mocker.patch(
        "swo_aws_extension.flows.steps.fixed_commitment.request_commitment_removal",
        autospec=True,
    )


@pytest.fixture
def build_context(
    order_factory, fulfillment_parameters_factory, mock_aws_client, mock_aws_apn_client
):
    def factory(
        transfer_status=ResponsibilityTransferStatus.ACCEPTED,
        scheduled_end=None,
        relationship_end_date="",
        responsibility_transfer_id=TRANSFER_ID,
        handshakes=(),
        offboard_execution_arn="",
    ):
        fixed_commitment_parameters = fulfillment_parameters_factory(
            offboard_execution_arn=offboard_execution_arn,
            responsibility_transfer_id=responsibility_transfer_id,
            relationship_end_date=relationship_end_date,
            relationship_id="rel-123456",
            channel_handshake_id="ch-123456",
        )
        context = InitialAWSContext.from_order_data(
            order_factory(fulfillment_parameters=fixed_commitment_parameters)
        )
        context.aws_client = mock_aws_client
        context.aws_apn_client = mock_aws_apn_client
        context.active_handshakes = list(handshakes)
        transfer = {"Id": TRANSFER_ID, "Status": transfer_status}
        if scheduled_end:
            transfer["EndTimestamp"] = scheduled_end
        mock_aws_client.get_responsibility_transfer_details.return_value = {
            "ResponsibilityTransfer": transfer
        }
        return context

    return factory


@pytest.mark.parametrize(
    "parameter_values",
    [
        {"relationship_end_date": SCHEDULED_END.isoformat()},
        {"offboard_execution_arn": "arn:aws:states:execution:1"},
    ],
)
def test_pre_step_skips_when_withdrawal_not_pending(build_context, config, parameter_values):
    context = build_context(**parameter_values)

    with pytest.raises(SkipStepError):
        ProcessFixedCommitment(config).pre_step(context)


def test_pre_step_proceeds(build_context, config):
    context = build_context()

    result = ProcessFixedCommitment(config).pre_step(context)

    assert result is None


def test_process_without_transfer_id_goes_to_cleanup(build_context, config, mpt_client):
    context = build_context(responsibility_transfer_id="")

    ProcessFixedCommitment(config).process(mpt_client, context)  # act

    assert context.withdrawal_skipped is True


def test_process_keeps_scheduled_end(
    build_context, config, mpt_client, mock_aws_apn_client, mock_request_commitment_removal
):
    context = build_context(scheduled_end=SCHEDULED_END)

    ProcessFixedCommitment(config).process(mpt_client, context)  # act

    assert (
        get_relationship_end_date(context.order),
        context.termination_scenario,
        context.withdrawal_skipped,
        mock_aws_apn_client.get_channel_handshakes_by_resource.called,
        mock_request_commitment_removal.called,
    ) == (
        SCHEDULED_END.isoformat(),
        TerminationScenarioEnum.END_DATE_ALREADY_SCHEDULED,
        False,
        False,
        False,
    )


def test_process_transfer_not_accepted_goes_to_cleanup(
    build_context, config, mpt_client, mock_aws_apn_client
):
    context = build_context(transfer_status=ResponsibilityTransferStatus.DECLINED)

    ProcessFixedCommitment(config).process(mpt_client, context)  # act

    assert (
        context.withdrawal_skipped,
        mock_aws_apn_client.get_channel_handshakes_by_resource.called,
    ) == (True, False)


@pytest.mark.parametrize(
    "handshakes",
    [
        [_build_handshake(ServicePeriodTypeEnum.FIXED_COMMITMENT_PERIOD, end_date=COMMITMENT_END)],
        [
            _build_handshake(ServicePeriodTypeEnum.MINIMUM_NOTICE_PERIOD),
            _build_handshake(
                ServicePeriodTypeEnum.FIXED_COMMITMENT_PERIOD, end_date=COMMITMENT_END
            ),
        ],
    ],
)
@freeze_time("2025-06-10 10:00:00")
def test_process_active_commitment_requests_removal_and_waits(
    build_context, config, mpt_client, mock_request_commitment_removal, handshakes
):
    context = build_context(handshakes=handshakes)

    with pytest.raises(ScheduleStepError):
        ProcessFixedCommitment(config).process(mpt_client, context)

    assert (
        mock_request_commitment_removal.call_count,
        get_relationship_end_date(context.order),
        context.withdrawal_skipped,
    ) == (1, "", False)


def test_process_handshakes_not_loaded_stops(
    build_context, config, mpt_client, mock_request_commitment_removal
):
    context = build_context()
    context.active_handshakes = None

    with pytest.raises(UnexpectedStopError, match="not loaded"):
        ProcessFixedCommitment(config).process(mpt_client, context)

    assert mock_request_commitment_removal.called is False


@pytest.mark.parametrize(
    "handshakes",
    [
        [],
        [_build_handshake(ServicePeriodTypeEnum.MINIMUM_NOTICE_PERIOD)],
        [
            _build_handshake(
                ServicePeriodTypeEnum.FIXED_COMMITMENT_PERIOD, end_date=EXPIRED_COMMITMENT_END
            )
        ],
    ],
)
@freeze_time("2025-06-10 10:00:00")
def test_process_without_active_commitment_continues(  # noqa: WPS211
    build_context,
    config,
    mpt_client,
    mock_aws_client,
    mock_aws_apn_client,
    mock_request_commitment_removal,
    handshakes,
):
    context = build_context(handshakes=handshakes)

    ProcessFixedCommitment(config).process(mpt_client, context)  # act

    assert (
        context.withdrawal_skipped,
        mock_request_commitment_removal.called,
        mock_aws_client.terminate_responsibility_transfer.called,
        mock_aws_apn_client.get_channel_handshakes_by_resource.called,
    ) == (False, False, False, False)


def test_post_step_saves_parameters(build_context, config, mpt_client, mock_update_order):
    context = build_context()
    order_id = context.order_id
    order_parameters = context.order["parameters"]

    ProcessFixedCommitment(config).post_step(mpt_client, context)  # act

    mock_update_order.assert_called_once_with(mpt_client, order_id, parameters=order_parameters)
