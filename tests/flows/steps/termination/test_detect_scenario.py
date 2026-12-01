import datetime as dt
import logging
from types import MappingProxyType

import pytest
from freezegun import freeze_time

from swo_aws_extension.aws.errors import AWSError
from swo_aws_extension.constants import (
    ChannelHandshakeStatusEnum,
    ResponsibilityTransferStatus,
    TerminationPhaseEnum,
    TerminationScenario,
)
from swo_aws_extension.flows.steps.errors import SkipStepError, UnexpectedStopError
from swo_aws_extension.flows.steps.termination.detect_scenario import DetectTerminationScenario
from swo_aws_extension.parameters import (
    get_relationship_end_date,
    get_termination_phase,
    get_termination_scenario,
)

NOW = "2026-12-01T10:00:00+00:00"
DECEMBER_END = dt.datetime.fromisoformat("2026-12-31T23:59:59.999000+00:00")
MARCH_END = dt.datetime.fromisoformat("2027-03-31T23:59:59.999000+00:00")
CUSTOMER_END = dt.datetime.fromisoformat("2027-01-31T23:59:59.999000+00:00")
NOTICE_SIGNED = MappingProxyType({
    "id": "ch-notice",
    "status": ChannelHandshakeStatusEnum.ACCEPTED.value,
    "detail": {"startServicePeriodHandshakeDetail": {"servicePeriodType": "MINIMUM_NOTICE_PERIOD"}},
})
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


def _stored_state(context):
    return (
        get_termination_scenario(context.order),
        get_relationship_end_date(context.order),
        get_termination_phase(context.order),
    )


def _set_transfer(mock_aws_client, end_timestamp=None):
    transfer = {"Status": ResponsibilityTransferStatus.ACCEPTED.value}
    if end_timestamp:
        transfer["EndTimestamp"] = end_timestamp
    mock_aws_client.get_responsibility_transfer_details.return_value = {
        "ResponsibilityTransfer": transfer
    }


@freeze_time(NOW)
def test_first_run_detects_and_stores_scenario(
    config, terminate_context_factory, mock_aws_client, mock_aws_apn_client, mpt_client
):
    context = terminate_context_factory()
    _set_transfer(mock_aws_client)
    mock_aws_apn_client.get_channel_handshakes_by_resource.return_value = [NOTICE_SIGNED]
    step = DetectTerminationScenario(config)
    step.pre_step(context)

    step.process(mpt_client, context)  # act

    assert _stored_state(context) == (
        TerminationScenario.NOTICE_PERIOD_SIGNED,
        MARCH_END.isoformat(),
        TerminationPhaseEnum.REQUEST_COMMITMENT_REMOVAL,
    )


@freeze_time(NOW)
def test_first_run_reads_aws_when_end_date_already_stored(
    config, terminate_context_factory, mock_aws_client, mock_aws_apn_client, mpt_client
):
    context = terminate_context_factory(relationship_end_date=DECEMBER_END.isoformat())
    _set_transfer(mock_aws_client, end_timestamp=CUSTOMER_END)
    mock_aws_apn_client.get_channel_handshakes_by_resource.return_value = [NOTICE_SIGNED]
    step = DetectTerminationScenario(config)
    step.pre_step(context)

    step.process(mpt_client, context)  # act

    assert _stored_state(context) == (
        TerminationScenario.CUSTOMER_WITHDRAWAL,
        CUSTOMER_END.isoformat(),
        TerminationPhaseEnum.REQUEST_COMMITMENT_REMOVAL,
    )


@freeze_time(NOW)
@pytest.mark.parametrize(
    ("fulfillment_values", "transfer", "expected_scenario"),
    [
        pytest.param(
            {},
            {"Status": ResponsibilityTransferStatus.ACCEPTED.value, "EndTimestamp": CUSTOMER_END},
            TerminationScenario.CUSTOMER_WITHDRAWAL,
            id="customer_withdrawal",
        ),
        pytest.param(
            {},
            {"Status": ResponsibilityTransferStatus.REQUESTED.value},
            TerminationScenario.NO_ACTIVE_TRANSFER,
            id="no_active_transfer",
        ),
        pytest.param(
            {"responsibility_transfer_id": ""},
            {"Status": ResponsibilityTransferStatus.ACCEPTED.value},
            TerminationScenario.NO_ACTIVE_TRANSFER,
            id="no_transfer_id",
        ),
    ],
)
def test_first_run_skips_partner_central_when_transfer_decides(
    config,
    terminate_context_factory,
    mock_aws_client,
    mock_aws_apn_client,
    mpt_client,
    fulfillment_values,
    transfer,
    expected_scenario,
):
    context = terminate_context_factory(**fulfillment_values)
    mock_aws_client.get_responsibility_transfer_details.return_value = {
        "ResponsibilityTransfer": transfer
    }
    step = DetectTerminationScenario(config)
    step.pre_step(context)

    step.process(mpt_client, context)  # act

    assert (
        context.termination_scenario,
        mock_aws_apn_client.get_channel_handshakes_by_resource.call_count,
    ) == (expected_scenario, 0)


@pytest.mark.parametrize(
    ("scenario", "phase"),
    [
        (TerminationScenario.NOTICE_PERIOD_SIGNED, TerminationPhaseEnum.WAIT_CLEANUP_DATE),
        (TerminationScenario.FIXED_COMMITMENT, TerminationPhaseEnum.REMOVE_BILLING_GROUP),
        (TerminationScenario.CUSTOMER_WITHDRAWAL, TerminationPhaseEnum.REMOVE_CUSTOMER_SCRIPTS),
    ],
)
def test_later_run_loads_stored_scenario_without_aws_calls(
    config, terminate_context_factory, mock_aws_client, mock_aws_apn_client, scenario, phase
):
    context = terminate_context_factory(
        termination_scenario=scenario,
        termination_phase=phase,
        relationship_end_date=MARCH_END.isoformat(),
    )
    step = DetectTerminationScenario(config)

    with pytest.raises(SkipStepError):
        step.pre_step(context)

    assert (context.termination_scenario, context.termination_effective_date) == (
        scenario,
        MARCH_END,
    )
    mock_aws_client.get_responsibility_transfer_details.assert_not_called()
    mock_aws_apn_client.get_channel_handshakes_by_resource.assert_not_called()


@freeze_time(NOW)
def test_recheck_keeps_active_commitment(
    config, terminate_context_factory, mock_aws_apn_client, mpt_client
):
    context = terminate_context_factory(
        termination_scenario=TerminationScenario.FIXED_COMMITMENT,
        termination_phase=TerminationPhaseEnum.WAIT_COMMITMENT_RELEASE,
    )
    mock_aws_apn_client.get_channel_handshakes_by_resource.return_value = [
        ACTIVE_COMMITMENT,
        NOTICE_SIGNED,
    ]
    step = DetectTerminationScenario(config)
    step.pre_step(context)

    step.process(mpt_client, context)  # act

    assert _stored_state(context) == (
        TerminationScenario.FIXED_COMMITMENT,
        "",
        TerminationPhaseEnum.WAIT_COMMITMENT_RELEASE,
    )


@freeze_time(NOW)
def test_recheck_released_commitment_with_signed_handshake(
    config, terminate_context_factory, mock_aws_apn_client, mpt_client
):
    context = terminate_context_factory(
        termination_scenario=TerminationScenario.FIXED_COMMITMENT,
        termination_phase=TerminationPhaseEnum.WAIT_COMMITMENT_RELEASE,
    )
    mock_aws_apn_client.get_channel_handshakes_by_resource.return_value = [NOTICE_SIGNED]
    step = DetectTerminationScenario(config)
    step.pre_step(context)

    step.process(mpt_client, context)  # act

    assert _stored_state(context) == (
        TerminationScenario.NOTICE_PERIOD_SIGNED,
        MARCH_END.isoformat(),
        TerminationPhaseEnum.SCHEDULE_WITHDRAWAL,
    )


@freeze_time(NOW)
def test_recheck_released_commitment_with_unsigned_handshake(
    config, terminate_context_factory, mock_aws_apn_client, mpt_client, caplog
):
    context = terminate_context_factory(
        termination_scenario=TerminationScenario.FIXED_COMMITMENT,
        termination_phase=TerminationPhaseEnum.WAIT_COMMITMENT_RELEASE,
    )
    mock_aws_apn_client.get_channel_handshakes_by_resource.return_value = [
        {**NOTICE_SIGNED, "status": ChannelHandshakeStatusEnum.PENDING.value}
    ]
    step = DetectTerminationScenario(config)
    step.pre_step(context)

    with caplog.at_level(logging.INFO):
        step.process(mpt_client, context)  # act

    assert _stored_state(context) == (
        TerminationScenario.NOTICE_PERIOD_NOT_SIGNED,
        DECEMBER_END.isoformat(),
        TerminationPhaseEnum.SCHEDULE_WITHDRAWAL,
    )
    assert (
        f"{context.order_id} - Fixed commitment released and the 90 day handshake ch-notice is"
        " not signed (status PENDING). Continuing with the notice period not signed"
    ) in caplog.messages


@freeze_time(NOW)
def test_recheck_released_commitment_without_channel_handshake(
    config, terminate_context_factory, mock_aws_apn_client, mpt_client, caplog
):
    context = terminate_context_factory(
        termination_scenario=TerminationScenario.FIXED_COMMITMENT,
        termination_phase=TerminationPhaseEnum.WAIT_COMMITMENT_RELEASE,
        channel_handshake_id="",
    )
    mock_aws_apn_client.get_channel_handshakes_by_resource.return_value = [NOTICE_SIGNED]
    step = DetectTerminationScenario(config)
    step.pre_step(context)

    with caplog.at_level(logging.INFO):
        step.process(mpt_client, context)  # act

    assert _stored_state(context) == (
        TerminationScenario.NO_COMMITMENT,
        DECEMBER_END.isoformat(),
        TerminationPhaseEnum.SCHEDULE_WITHDRAWAL,
    )
    assert (
        f"{context.order_id} - Fixed commitment released and the order has no 90 day handshake."
        " Continuing with no commitment"
    ) in caplog.messages


@freeze_time(NOW)
def test_recheck_follows_changed_customer_withdrawal(
    config, terminate_context_factory, mock_aws_client, mpt_client
):
    context = terminate_context_factory(
        termination_scenario=TerminationScenario.CUSTOMER_WITHDRAWAL,
        termination_phase=TerminationPhaseEnum.WAIT_CLEANUP_DATE,
        relationship_end_date=DECEMBER_END.isoformat(),
    )
    _set_transfer(mock_aws_client, end_timestamp=CUSTOMER_END)
    step = DetectTerminationScenario(config)
    step.pre_step(context)

    step.process(mpt_client, context)  # act

    assert _stored_state(context) == (
        TerminationScenario.CUSTOMER_WITHDRAWAL,
        CUSTOMER_END.isoformat(),
        TerminationPhaseEnum.WAIT_CLEANUP_DATE,
    )


@freeze_time(NOW)
def test_recheck_detects_again_cancelled_customer_withdrawal(
    config, terminate_context_factory, mock_aws_client, mock_aws_apn_client, mpt_client
):
    context = terminate_context_factory(
        termination_scenario=TerminationScenario.CUSTOMER_WITHDRAWAL,
        termination_phase=TerminationPhaseEnum.WAIT_CLEANUP_DATE,
        relationship_end_date=CUSTOMER_END.isoformat(),
    )
    _set_transfer(mock_aws_client)
    mock_aws_apn_client.get_channel_handshakes_by_resource.return_value = [NOTICE_SIGNED]
    step = DetectTerminationScenario(config)
    step.pre_step(context)

    step.process(mpt_client, context)  # act

    assert _stored_state(context) == (
        TerminationScenario.NOTICE_PERIOD_SIGNED,
        MARCH_END.isoformat(),
        TerminationPhaseEnum.REQUEST_COMMITMENT_REMOVAL,
    )


@freeze_time(NOW)
def test_detection_uses_injected_handshake_source(
    config, terminate_context_factory, mock_aws_client, mock_aws_apn_client, mpt_client
):
    context = terminate_context_factory()
    _set_transfer(mock_aws_client)
    step = DetectTerminationScenario(
        config, handshake_source=lambda _: [ACTIVE_COMMITMENT, NOTICE_SIGNED]
    )

    step.process(mpt_client, context)  # act

    assert context.termination_scenario == TerminationScenario.FIXED_COMMITMENT


@freeze_time(NOW)
def test_detection_stops_when_handshake_not_found(
    config, terminate_context_factory, mock_aws_client, mock_aws_apn_client, mpt_client
):
    context = terminate_context_factory()
    _set_transfer(mock_aws_client)
    mock_aws_apn_client.get_channel_handshakes_by_resource.return_value = []
    step = DetectTerminationScenario(config)

    with pytest.raises(UnexpectedStopError):
        step.process(mpt_client, context)


def test_detection_stops_on_aws_error(
    config, terminate_context_factory, mock_aws_client, mpt_client
):
    context = terminate_context_factory()
    mock_aws_client.get_responsibility_transfer_details.side_effect = AWSError("boom")
    step = DetectTerminationScenario(config)

    with pytest.raises(UnexpectedStopError):
        step.process(mpt_client, context)


def test_detection_without_transfer_id_skips_aws(
    config, terminate_context_factory, mock_aws_client, mock_aws_apn_client, mpt_client
):
    context = terminate_context_factory(responsibility_transfer_id="")
    mock_aws_apn_client.get_channel_handshakes_by_resource.return_value = [NOTICE_SIGNED]
    step = DetectTerminationScenario(config)

    step.process(mpt_client, context)  # act

    assert context.termination_scenario == TerminationScenario.NO_ACTIVE_TRANSFER
    mock_aws_client.get_responsibility_transfer_details.assert_not_called()


def test_post_step_saves_parameters(config, terminate_context_factory, mocker, mpt_client):
    context = terminate_context_factory()
    mock_update = mocker.patch(
        "swo_aws_extension.flows.steps.termination.detect_scenario.update_order",
        autospec=True,
        return_value=context.order,
    )
    step = DetectTerminationScenario(config)

    step.post_step(mpt_client, context)  # act

    mock_update.assert_called_once_with(
        mpt_client, context.order_id, parameters=context.order["parameters"]
    )


@freeze_time(NOW)
def test_detection_searches_commitment_without_channel_handshake(
    config, terminate_context_factory, mock_aws_client, mock_aws_apn_client, mpt_client
):
    context = terminate_context_factory(channel_handshake_id="")
    _set_transfer(mock_aws_client)
    mock_aws_apn_client.get_channel_handshakes_by_resource.return_value = [ACTIVE_COMMITMENT]
    step = DetectTerminationScenario(config)

    step.process(mpt_client, context)  # act

    assert context.termination_scenario == TerminationScenario.FIXED_COMMITMENT
    mock_aws_apn_client.get_channel_handshakes_by_resource.assert_called_once_with("rel-123456")


@freeze_time(NOW)
def test_recheck_released_commitment_with_missing_handshake(
    config, terminate_context_factory, mock_aws_apn_client, mpt_client, caplog
):
    context = terminate_context_factory(
        termination_scenario=TerminationScenario.FIXED_COMMITMENT,
        termination_phase=TerminationPhaseEnum.WAIT_COMMITMENT_RELEASE,
    )
    mock_aws_apn_client.get_channel_handshakes_by_resource.return_value = []
    step = DetectTerminationScenario(config)
    step.pre_step(context)

    with caplog.at_level(logging.INFO):
        step.process(mpt_client, context)  # act

    assert _stored_state(context) == (
        TerminationScenario.NO_COMMITMENT,
        DECEMBER_END.isoformat(),
        TerminationPhaseEnum.SCHEDULE_WITHDRAWAL,
    )
    assert (
        f"{context.order_id} - Fixed commitment released and the 90 day handshake ch-notice is"
        " not found. Continuing with no commitment"
    ) in caplog.messages
