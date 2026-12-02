import datetime as dt
import logging

import pytest
from freezegun import freeze_time

from swo_aws_extension.aws.errors import AWSError, TerminateResponsibilityTransferError
from swo_aws_extension.constants import (
    ChannelHandshakeStatusEnum,
    ResponsibilityTransferStatus,
    ServicePeriodTypeEnum,
    TerminationPhasesEnum,
    TerminationScenarioEnum,
)
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.errors import (
    AlreadyProcessedStepError,
    ScheduleStepError,
    SkipStepError,
    UnexpectedStopError,
)
from swo_aws_extension.flows.steps.notice_period import ProcessNoticePeriod
from swo_aws_extension.parameters import get_relationship_end_date, get_termination_phase

TRANSFER_ID = "rt-8lr3q6sn"
JUNE_END = dt.datetime.fromisoformat("2025-06-30T23:59:59.999000+00:00")
SEPTEMBER_END = dt.datetime.fromisoformat("2025-09-30T23:59:59.999000+00:00")
COMMITMENT_END = dt.datetime.fromisoformat("2026-01-01T00:00:00+00:00")
SCHEDULED_END = dt.datetime.fromisoformat("2025-08-31T23:59:59+00:00")


def _build_handshake(service_period_type, end_date=None, minimum_notice_days="90"):
    detail = {
        "servicePeriodType": service_period_type.value,
        "minimumNoticeDays": minimum_notice_days,
    }
    if end_date:
        detail["endDate"] = end_date
    return {
        "id": "ch-123456",
        "status": ChannelHandshakeStatusEnum.ACCEPTED.value,
        "detail": {"startServicePeriodHandshakeDetail": detail},
    }


def _build_error(code="InvalidInputException", reason=""):
    return TerminateResponsibilityTransferError(code, reason, "AWS message")


@pytest.fixture
def mock_update_order(mocker):
    return mocker.patch(
        "swo_aws_extension.flows.steps.notice_period.update_order",
        autospec=True,
        side_effect=lambda _client, _order_id, **kwargs: {"parameters": kwargs["parameters"]},
    )


@pytest.fixture
def mock_notify(mocker):
    return mocker.patch(
        "swo_aws_extension.flows.steps.notice_period.notify_one_time_error", autospec=True
    )


@pytest.fixture
def build_context(
    order_factory, fulfillment_parameters_factory, mock_aws_client, mock_aws_apn_client
):
    def factory(
        termination_phase=TerminationPhasesEnum.PROCESS_NOTICE_PERIOD,
        relationship_end_date="",
        responsibility_transfer_id=TRANSFER_ID,
        handshakes=(),
    ):
        terminate_parameters = fulfillment_parameters_factory(
            termination_phase=termination_phase,
            responsibility_transfer_id=responsibility_transfer_id,
            relationship_end_date=relationship_end_date,
            channel_handshake_id="ch-123456",
        )
        context = InitialAWSContext.from_order_data(
            order_factory(fulfillment_parameters=terminate_parameters)
        )
        context.aws_client = mock_aws_client
        context.aws_apn_client = mock_aws_apn_client
        context.active_handshakes = list(handshakes)
        return context

    return factory


def test_pre_step_skips_other_phase(build_context, config):
    context = build_context(termination_phase=TerminationPhasesEnum.WAIT_RELATIONSHIP_END)

    with pytest.raises(SkipStepError):
        ProcessNoticePeriod(config).pre_step(context)


def test_pre_step_skips_when_end_date_saved(build_context, config):
    context = build_context(relationship_end_date=SCHEDULED_END.isoformat())

    with pytest.raises(AlreadyProcessedStepError):
        ProcessNoticePeriod(config).pre_step(context)

    assert get_termination_phase(context.order) == TerminationPhasesEnum.CREATE_TERMINATION_TICKET


def test_pre_step_proceeds(build_context, config):
    context = build_context()

    result = ProcessNoticePeriod(config).pre_step(context)

    assert result is None


def test_process_without_transfer_id_goes_to_cleanup(build_context, config, mpt_client):
    context = build_context(responsibility_transfer_id="")

    ProcessNoticePeriod(config).process(mpt_client, context)  # act

    assert get_termination_phase(context.order) == TerminationPhasesEnum.OFFBOARD_CUSTOMER


@freeze_time("2025-06-10 10:00:00")
def test_process_without_handshake_withdraws_end_of_month(
    build_context, config, mpt_client, mock_aws_client
):
    context = build_context()

    ProcessNoticePeriod(config).process(mpt_client, context)  # act

    mock_aws_client.terminate_responsibility_transfer.assert_called_once_with(
        TRANSFER_ID, end_timestamp=JUNE_END
    )
    assert (
        get_relationship_end_date(context.order),
        get_termination_phase(context.order),
        context.termination_scenario,
    ) == (
        JUNE_END.isoformat(),
        TerminationPhasesEnum.CREATE_TERMINATION_TICKET,
        TerminationScenarioEnum.NO_COMMITMENT,
    )


@freeze_time("2025-06-10 10:00:00")
def test_process_notice_period_uses_handshake_days(
    build_context, config, mpt_client, mock_aws_client
):
    context = build_context(
        handshakes=[_build_handshake(ServicePeriodTypeEnum.MINIMUM_NOTICE_PERIOD)],
    )

    ProcessNoticePeriod(config).process(mpt_client, context)  # act

    mock_aws_client.terminate_responsibility_transfer.assert_called_once_with(
        TRANSFER_ID, end_timestamp=SEPTEMBER_END
    )


def test_process_handshakes_not_loaded_stops(build_context, config, mpt_client, mock_aws_client):
    context = build_context()
    context.active_handshakes = None

    with pytest.raises(UnexpectedStopError, match="not loaded"):
        ProcessNoticePeriod(config).process(mpt_client, context)

    assert (
        get_relationship_end_date(context.order),
        mock_aws_client.terminate_responsibility_transfer.called,
    ) == ("", False)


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
def test_process_active_fixed_commitment_stops(
    build_context, config, mpt_client, mock_aws_client, handshakes
):
    context = build_context(handshakes=handshakes)

    with pytest.raises(UnexpectedStopError):
        ProcessNoticePeriod(config).process(mpt_client, context)

    assert (
        get_relationship_end_date(context.order),
        mock_aws_client.terminate_responsibility_transfer.called,
    ) == ("", False)


@pytest.mark.parametrize(
    ("error", "expected_log"),
    [
        (_build_error(reason="INVALID_END_DATE"), ("ERROR", True)),
        (_build_error(), ("ERROR", True)),
        (_build_error(reason="OTHER_REASON"), ("ERROR", True)),
    ],
)
@freeze_time("2025-06-10 10:00:00")
def test_process_retries_without_teams(
    build_context, config, mpt_client, mock_aws_client, mock_notify, caplog, error, expected_log
):
    context = build_context()
    mock_aws_client.terminate_responsibility_transfer.side_effect = error
    caplog.set_level(logging.INFO)

    with pytest.raises(ScheduleStepError):
        ProcessNoticePeriod(config).process(mpt_client, context)

    log_record = caplog.records[-1]
    assert (
        get_relationship_end_date(context.order),
        mock_notify.call_count,
        (log_record.levelname, log_record.exc_info is not None),
    ) == ("", 0, expected_log)


@freeze_time("2025-06-30 10:00:00")
def test_process_end_date_today_too_early_retries(
    build_context, config, mpt_client, mock_aws_client, mock_notify
):
    context = build_context()
    mock_aws_client.terminate_responsibility_transfer.side_effect = _build_error(
        reason="END_DATE_TOO_EARLY"
    )

    with pytest.raises(ScheduleStepError):
        ProcessNoticePeriod(config).process(mpt_client, context)

    mock_notify.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [
        _build_error(code="ResponsibilityTransferAlreadyInStatusException"),
        _build_error(code="InvalidResponsibilityTransferTransitionException"),
        _build_error(
            code="ConstraintViolationException", reason="TRANSFER_RESPONSIBILITY_UPDATE_NOT_ALLOWED"
        ),
    ],
)
@freeze_time("2025-06-10 10:00:00")
def test_process_transfer_state_with_end_date_stores_it(
    build_context, config, mpt_client, mock_aws_client, mock_notify, error
):
    context = build_context()
    mock_aws_client.terminate_responsibility_transfer.side_effect = error
    mock_aws_client.get_responsibility_transfer_details.return_value = {
        "ResponsibilityTransfer": {"EndTimestamp": SCHEDULED_END}
    }

    ProcessNoticePeriod(config).process(mpt_client, context)  # act

    assert (
        get_relationship_end_date(context.order),
        get_termination_phase(context.order),
        mock_notify.call_count,
    ) == (SCHEDULED_END.isoformat(), TerminationPhasesEnum.CREATE_TERMINATION_TICKET, 0)


@freeze_time("2025-06-10 10:00:00")
def test_process_transfer_state_declined_goes_to_cleanup(
    build_context, config, mpt_client, mock_aws_client, mock_notify
):
    context = build_context()
    mock_aws_client.terminate_responsibility_transfer.side_effect = _build_error(
        code="InvalidResponsibilityTransferTransitionException"
    )
    mock_aws_client.get_responsibility_transfer_details.return_value = {
        "ResponsibilityTransfer": {"Status": ResponsibilityTransferStatus.DECLINED}
    }

    ProcessNoticePeriod(config).process(mpt_client, context)  # act

    assert (get_termination_phase(context.order), mock_notify.call_count) == (
        TerminationPhasesEnum.OFFBOARD_CUSTOMER,
        1,
    )


@freeze_time("2025-06-10 10:00:00")
def test_process_transfer_state_other_status_stops(
    build_context, config, mpt_client, mock_aws_client
):
    context = build_context()
    mock_aws_client.terminate_responsibility_transfer.side_effect = _build_error(
        code="InvalidResponsibilityTransferTransitionException"
    )
    mock_aws_client.get_responsibility_transfer_details.return_value = {
        "ResponsibilityTransfer": {"Status": ResponsibilityTransferStatus.REQUESTED}
    }

    with pytest.raises(UnexpectedStopError):
        ProcessNoticePeriod(config).process(mpt_client, context)


@pytest.mark.parametrize(
    "error",
    [
        _build_error(code="ResponsibilityTransferNotFoundException"),
        _build_error(reason="END_DATE_NOT_END_OF_MONTH"),
        _build_error(reason="END_DATE_TOO_EARLY"),
        _build_error(reason="END_DATE_TOO_LATE"),
        _build_error(code="AccessDeniedException"),
        _build_error(code="TooManyRequestsException"),
        _build_error(code="ServiceException"),
        _build_error(code="ConcurrentModificationException"),
        _build_error(code="UnmappedNewException", reason="UNMAPPED_REASON"),
        AWSError("Boto3 SDK error"),
    ],
)
@freeze_time("2025-06-10 10:00:00")
def test_process_other_errors_stop_with_teams(
    build_context, config, mpt_client, mock_aws_client, caplog, error
):
    context = build_context()
    mock_aws_client.terminate_responsibility_transfer.side_effect = error
    caplog.set_level(logging.INFO)

    with pytest.raises(UnexpectedStopError):
        ProcessNoticePeriod(config).process(mpt_client, context)

    log_record = caplog.records[-1]
    assert (log_record.levelname, log_record.exc_info is not None) == ("ERROR", True)


def test_post_step_saves_parameters(build_context, config, mpt_client, mock_update_order):
    context = build_context()
    order_id = context.order_id
    order_parameters = context.order["parameters"]

    ProcessNoticePeriod(config).post_step(mpt_client, context)  # act

    mock_update_order.assert_called_once_with(mpt_client, order_id, parameters=order_parameters)
