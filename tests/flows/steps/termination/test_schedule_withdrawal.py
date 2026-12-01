import datetime as dt

import pytest
from freezegun import freeze_time

from swo_aws_extension.aws.errors import AWSError, InvalidDateInTerminateResponsibilityError
from swo_aws_extension.constants import TerminationPhaseEnum, TerminationScenario
from swo_aws_extension.flows.steps.errors import FailStepError, UnexpectedStopError
from swo_aws_extension.flows.steps.termination.schedule_withdrawal import (
    ScheduleTransferWithdrawal,
)
from swo_aws_extension.parameters import get_relationship_end_date

NOW = "2026-12-01T10:00:00+00:00"
END_DATE = dt.datetime.fromisoformat("2027-03-31T23:59:59.999000+00:00")
DECEMBER_END = dt.datetime.fromisoformat("2026-12-31T23:59:59.999000+00:00")
JANUARY_END = dt.datetime.fromisoformat("2027-01-31T23:59:59.999000+00:00")
PAST_END = dt.datetime.fromisoformat("2026-10-31T23:59:59.999000+00:00")
AWS_END_DATE = dt.datetime.fromisoformat("2027-01-31T23:59:59.999000+00:00")


@pytest.fixture
def withdrawal_context(terminate_context_factory, mock_aws_client):
    context = terminate_context_factory(
        termination_phase=TerminationPhaseEnum.SCHEDULE_WITHDRAWAL,
        relationship_end_date=END_DATE.isoformat(),
    )
    context.termination_scenario = TerminationScenario.NOTICE_PERIOD_SIGNED
    context.termination_effective_date = END_DATE
    mock_aws_client.get_responsibility_transfer_details.return_value = {
        "ResponsibilityTransfer": {"Status": "ACCEPTED"}
    }
    return context


@freeze_time(NOW)
def test_process_schedules_withdrawal_on_stored_end_date(
    config, withdrawal_context, mock_aws_client, mpt_client
):
    step = ScheduleTransferWithdrawal(config)

    step.process(mpt_client, withdrawal_context)  # act

    mock_aws_client.terminate_responsibility_transfer.assert_called_once_with(
        "rt-8lr3q6sn", end_timestamp=END_DATE
    )


@pytest.mark.parametrize(
    ("now", "stored_end", "scenario", "expected_end"),
    [
        (NOW, PAST_END, TerminationScenario.NO_COMMITMENT, DECEMBER_END),
        (NOW, PAST_END, TerminationScenario.NOTICE_PERIOD_SIGNED, END_DATE),
        (NOW, PAST_END, TerminationScenario.NOTICE_PERIOD_NOT_SIGNED, DECEMBER_END),
        (NOW, None, TerminationScenario.NO_COMMITMENT, DECEMBER_END),
        (
            "2026-12-31T10:00:00+00:00",
            DECEMBER_END,
            TerminationScenario.NOTICE_PERIOD_NOT_SIGNED,
            JANUARY_END,
        ),
    ],
)
def test_process_recomputes_stale_end_date(
    config,
    withdrawal_context,
    mock_aws_client,
    mpt_client,
    now,
    stored_end,
    scenario,
    expected_end,
):
    withdrawal_context.termination_scenario = scenario
    withdrawal_context.termination_effective_date = stored_end
    step = ScheduleTransferWithdrawal(config)

    with freeze_time(now):
        step.process(mpt_client, withdrawal_context)  # act

    assert (
        mock_aws_client.terminate_responsibility_transfer.call_args.kwargs["end_timestamp"],
        get_relationship_end_date(withdrawal_context.order),
    ) == (expected_end, expected_end.isoformat())


def test_process_keeps_end_date_already_in_aws(
    config, withdrawal_context, mock_aws_client, mpt_client
):
    mock_aws_client.get_responsibility_transfer_details.return_value = {
        "ResponsibilityTransfer": {"Status": "ACCEPTED", "EndTimestamp": AWS_END_DATE}
    }
    step = ScheduleTransferWithdrawal(config)

    step.process(mpt_client, withdrawal_context)  # act

    assert get_relationship_end_date(withdrawal_context.order) == AWS_END_DATE.isoformat()
    mock_aws_client.terminate_responsibility_transfer.assert_not_called()


@freeze_time(NOW)
def test_process_fails_order_on_invalid_date(
    config, withdrawal_context, mock_aws_client, mpt_client
):
    mock_aws_client.terminate_responsibility_transfer.side_effect = (
        InvalidDateInTerminateResponsibilityError("invalid date", END_DATE)
    )
    step = ScheduleTransferWithdrawal(config)

    with pytest.raises(FailStepError):
        step.process(mpt_client, withdrawal_context)


@freeze_time(NOW)
@pytest.mark.parametrize(
    "failing_call", ["get_responsibility_transfer_details", "terminate_responsibility_transfer"]
)
def test_process_stops_on_aws_error(
    config, withdrawal_context, mock_aws_client, mpt_client, failing_call
):
    getattr(mock_aws_client, failing_call).side_effect = AWSError("boom")
    step = ScheduleTransferWithdrawal(config)

    with pytest.raises(UnexpectedStopError):
        step.process(mpt_client, withdrawal_context)
