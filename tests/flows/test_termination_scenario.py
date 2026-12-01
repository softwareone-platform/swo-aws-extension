import datetime as dt
from types import MappingProxyType

import pytest

from swo_aws_extension.constants import (
    ChannelHandshakeStatusEnum,
    ResponsibilityTransferStatus,
    ServicePeriodTypeEnum,
    TerminationScenario,
)
from swo_aws_extension.flows.termination_scenario import (
    ChannelHandshakeNotFoundError,
    TerminationOrderParameters,
    detect_released_commitment_scenario,
    detect_scenario_from_transfer,
    detect_termination_scenario,
    get_termination_end_date,
    has_active_commitment,
    is_schedulable_end_date,
)

NOW = dt.datetime.fromisoformat("2026-12-01T10:00:00+00:00")
DECEMBER_END = dt.datetime.fromisoformat("2026-12-31T23:59:59.999000+00:00")
MARCH_END = dt.datetime.fromisoformat("2027-03-31T23:59:59.999000+00:00")
CUSTOMER_END = dt.datetime.fromisoformat("2027-01-31T23:59:59.999000+00:00")
NOTICE_HANDSHAKE_ID = "ch-notice"
ORDER_PARAMETERS = TerminationOrderParameters(
    relationship_id="rel-123456", channel_handshake_id=NOTICE_HANDSHAKE_ID
)
ACTIVE_TRANSFER = MappingProxyType({"Status": ResponsibilityTransferStatus.ACCEPTED.value})


def _handshake(period_type, status, handshake_id="ch-fixed", end_date=None):
    detail = {"servicePeriodType": period_type.value}
    if end_date:
        detail["endDate"] = end_date
    return {
        "id": handshake_id,
        "status": status.value,
        "detail": {"startServicePeriodHandshakeDetail": detail},
    }


def _notice_handshake(status):
    return _handshake(
        ServicePeriodTypeEnum.MINIMUM_NOTICE_PERIOD, status, handshake_id=NOTICE_HANDSHAKE_ID
    )


def test_row1_customer_withdrawal():
    transfer = {**ACTIVE_TRANSFER, "EndTimestamp": CUSTOMER_END}

    result = detect_termination_scenario(transfer, [], ORDER_PARAMETERS, NOW)

    assert result == TerminationScenario.CUSTOMER_WITHDRAWAL


@pytest.mark.parametrize(
    "transfer",
    [{}, {"Status": ResponsibilityTransferStatus.REQUESTED.value}],
)
def test_row2_no_active_transfer(transfer):
    result = detect_termination_scenario(transfer, [], ORDER_PARAMETERS, NOW)

    assert result == TerminationScenario.NO_ACTIVE_TRANSFER


def _fixed_commitment(status, end_date):
    return _handshake(ServicePeriodTypeEnum.FIXED_COMMITMENT_PERIOD, status, end_date=end_date)


ACTIVE_COMMITMENT_END = dt.datetime.fromisoformat("2027-06-30T23:59:59+00:00")
COMMITMENT_IN_TIME_END = dt.datetime.fromisoformat("2026-12-31T23:59:59.999000+00:00")


@pytest.mark.parametrize("relationship_id", ["", None])
def test_row3_no_relationship(relationship_id):
    order_parameters = TerminationOrderParameters(relationship_id, NOTICE_HANDSHAKE_ID)
    handshakes = [
        _fixed_commitment(ChannelHandshakeStatusEnum.ACCEPTED, ACTIVE_COMMITMENT_END),
        _notice_handshake(ChannelHandshakeStatusEnum.ACCEPTED),
    ]

    result = detect_termination_scenario(ACTIVE_TRANSFER, handshakes, order_parameters, NOW)

    assert result == TerminationScenario.NO_COMMITMENT


@pytest.mark.parametrize("channel_handshake_id", [NOTICE_HANDSHAKE_ID, ""])
def test_row4_fixed_commitment_after_candidate_end_date(channel_handshake_id):
    order_parameters = TerminationOrderParameters("rel-123456", channel_handshake_id)
    handshakes = [
        _fixed_commitment(ChannelHandshakeStatusEnum.ACCEPTED, ACTIVE_COMMITMENT_END),
        _notice_handshake(ChannelHandshakeStatusEnum.ACCEPTED),
    ]

    result = detect_termination_scenario(ACTIVE_TRANSFER, handshakes, order_parameters, NOW)

    assert result == TerminationScenario.FIXED_COMMITMENT


@pytest.mark.parametrize(
    "handshakes",
    [
        [],
        [_fixed_commitment(ChannelHandshakeStatusEnum.ACCEPTED, COMMITMENT_IN_TIME_END)],
        [_fixed_commitment(ChannelHandshakeStatusEnum.PENDING, ACTIVE_COMMITMENT_END)],
    ],
)
def test_row5_no_channel_handshake(handshakes):
    order_parameters = TerminationOrderParameters("rel-123456", "")

    result = detect_termination_scenario(ACTIVE_TRANSFER, handshakes, order_parameters, NOW)

    assert result == TerminationScenario.NO_COMMITMENT


@pytest.mark.parametrize(
    "commitments",
    [
        [],
        [_fixed_commitment(ChannelHandshakeStatusEnum.ACCEPTED, COMMITMENT_IN_TIME_END)],
        [_fixed_commitment(ChannelHandshakeStatusEnum.EXPIRED, ACTIVE_COMMITMENT_END)],
    ],
)
def test_row6_notice_period_signed(commitments):
    handshakes = [*commitments, _notice_handshake(ChannelHandshakeStatusEnum.ACCEPTED)]

    result = detect_termination_scenario(ACTIVE_TRANSFER, handshakes, ORDER_PARAMETERS, NOW)

    assert result == TerminationScenario.NOTICE_PERIOD_SIGNED


@pytest.mark.parametrize(
    "status",
    [
        ChannelHandshakeStatusEnum.PENDING,
        ChannelHandshakeStatusEnum.REJECTED,
        ChannelHandshakeStatusEnum.CANCELED,
        ChannelHandshakeStatusEnum.EXPIRED,
    ],
)
def test_row7_notice_period_not_signed(status):
    handshakes = [
        _fixed_commitment(ChannelHandshakeStatusEnum.ACCEPTED, COMMITMENT_IN_TIME_END),
        _notice_handshake(status),
    ]

    result = detect_termination_scenario(ACTIVE_TRANSFER, handshakes, ORDER_PARAMETERS, NOW)

    assert result == TerminationScenario.NOTICE_PERIOD_NOT_SIGNED


def test_detect_raises_when_order_handshake_missing():
    handshakes = [
        _handshake(ServicePeriodTypeEnum.MINIMUM_NOTICE_PERIOD, ChannelHandshakeStatusEnum.ACCEPTED)
    ]

    with pytest.raises(ChannelHandshakeNotFoundError):
        detect_termination_scenario(ACTIVE_TRANSFER, handshakes, ORDER_PARAMETERS, NOW)


@pytest.mark.parametrize(
    ("handshakes", "expected"),
    [
        (
            [
                _handshake(
                    ServicePeriodTypeEnum.FIXED_COMMITMENT_PERIOD,
                    ChannelHandshakeStatusEnum.ACCEPTED,
                    end_date=dt.datetime.fromisoformat("2027-01-01T00:00:00+00:00"),
                )
            ],
            True,
        ),
        (
            [
                _handshake(
                    ServicePeriodTypeEnum.FIXED_COMMITMENT_PERIOD,
                    ChannelHandshakeStatusEnum.ACCEPTED,
                    end_date=dt.datetime.fromisoformat("2026-11-30T23:59:59+00:00"),
                )
            ],
            False,
        ),
        (
            [
                _handshake(
                    ServicePeriodTypeEnum.FIXED_COMMITMENT_PERIOD,
                    ChannelHandshakeStatusEnum.EXPIRED,
                    end_date=dt.datetime.fromisoformat("2027-06-30T23:59:59+00:00"),
                )
            ],
            False,
        ),
        ([], False),
    ],
)
def test_has_active_commitment(handshakes, expected):
    result = has_active_commitment(handshakes, NOW)

    assert result is expected


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        (TerminationScenario.CUSTOMER_WITHDRAWAL, CUSTOMER_END),
        (TerminationScenario.NOTICE_PERIOD_SIGNED, MARCH_END),
        (TerminationScenario.NO_COMMITMENT, DECEMBER_END),
        (TerminationScenario.NOTICE_PERIOD_NOT_SIGNED, DECEMBER_END),
        (TerminationScenario.FIXED_COMMITMENT, None),
        (TerminationScenario.NO_ACTIVE_TRANSFER, None),
    ],
)
def test_get_termination_end_date(scenario, expected):
    transfer = {**ACTIVE_TRANSFER, "EndTimestamp": CUSTOMER_END}

    result = get_termination_end_date(scenario, transfer, NOW)

    assert result == expected


def test_order_parameters_from_order(order_factory, fulfillment_parameters_factory):
    order = order_factory(
        fulfillment_parameters=fulfillment_parameters_factory(
            relationship_id="rel-1", channel_handshake_id="ch-1"
        )
    )

    result = TerminationOrderParameters.from_order(order)

    assert result == TerminationOrderParameters(
        relationship_id="rel-1", channel_handshake_id="ch-1"
    )


@pytest.mark.parametrize(
    ("channel_handshake_id", "status", "expected"),
    [
        (
            NOTICE_HANDSHAKE_ID,
            ChannelHandshakeStatusEnum.ACCEPTED,
            TerminationScenario.NOTICE_PERIOD_SIGNED,
        ),
        (
            NOTICE_HANDSHAKE_ID,
            ChannelHandshakeStatusEnum.PENDING,
            TerminationScenario.NOTICE_PERIOD_NOT_SIGNED,
        ),
        (
            NOTICE_HANDSHAKE_ID,
            ChannelHandshakeStatusEnum.EXPIRED,
            TerminationScenario.NOTICE_PERIOD_NOT_SIGNED,
        ),
        ("", ChannelHandshakeStatusEnum.ACCEPTED, TerminationScenario.NO_COMMITMENT),
        ("ch-missing", ChannelHandshakeStatusEnum.ACCEPTED, TerminationScenario.NO_COMMITMENT),
    ],
)
def test_detect_released_commitment_scenario(channel_handshake_id, status, expected):
    order_parameters = TerminationOrderParameters("rel-123456", channel_handshake_id)
    handshakes = [
        _fixed_commitment(ChannelHandshakeStatusEnum.ACCEPTED, COMMITMENT_IN_TIME_END),
        _notice_handshake(status),
    ]

    result = detect_released_commitment_scenario(handshakes, order_parameters)

    assert result == expected


@pytest.mark.parametrize(
    ("channel_handshake_id", "status"),
    [
        (NOTICE_HANDSHAKE_ID, ChannelHandshakeStatusEnum.ACCEPTED),
        (NOTICE_HANDSHAKE_ID, ChannelHandshakeStatusEnum.PENDING),
        (NOTICE_HANDSHAKE_ID, ChannelHandshakeStatusEnum.REJECTED),
        (NOTICE_HANDSHAKE_ID, ChannelHandshakeStatusEnum.CANCELED),
        (NOTICE_HANDSHAKE_ID, ChannelHandshakeStatusEnum.EXPIRED),
        ("", ChannelHandshakeStatusEnum.ACCEPTED),
    ],
)
def test_released_commitment_agrees_with_fresh_detection(channel_handshake_id, status):
    order_parameters = TerminationOrderParameters("rel-123456", channel_handshake_id)
    handshakes = [
        _fixed_commitment(ChannelHandshakeStatusEnum.ACCEPTED, COMMITMENT_IN_TIME_END),
        _notice_handshake(status),
    ]

    result = detect_released_commitment_scenario(handshakes, order_parameters)

    assert result == detect_termination_scenario(ACTIVE_TRANSFER, handshakes, order_parameters, NOW)


@pytest.mark.parametrize(
    ("transfer", "order_parameters", "expected"),
    [
        (
            {"Status": ResponsibilityTransferStatus.ACCEPTED.value, "EndTimestamp": CUSTOMER_END},
            ORDER_PARAMETERS,
            TerminationScenario.CUSTOMER_WITHDRAWAL,
        ),
        ({}, ORDER_PARAMETERS, TerminationScenario.NO_ACTIVE_TRANSFER),
        (
            ACTIVE_TRANSFER,
            TerminationOrderParameters(relationship_id="", channel_handshake_id=""),
            TerminationScenario.NO_COMMITMENT,
        ),
        (ACTIVE_TRANSFER, ORDER_PARAMETERS, None),
    ],
)
def test_detect_scenario_from_transfer(transfer, order_parameters, expected):
    result = detect_scenario_from_transfer(transfer, order_parameters)

    assert result == expected


@pytest.mark.parametrize(
    ("end_date", "now", "expected"),
    [
        (DECEMBER_END, NOW, True),
        (MARCH_END, NOW, True),
        (dt.datetime.fromisoformat("2026-11-30T23:59:59.999000+00:00"), NOW, False),
        (DECEMBER_END, dt.datetime.fromisoformat("2026-12-31T10:00:00+00:00"), False),
    ],
)
def test_is_schedulable_end_date(end_date, now, expected):
    result = is_schedulable_end_date(end_date, now)

    assert result is expected
