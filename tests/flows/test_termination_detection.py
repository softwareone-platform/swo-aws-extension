import datetime as dt
import logging
from types import MappingProxyType

import pytest

from swo_aws_extension.aws.errors import AWSError
from swo_aws_extension.constants import ServicePeriodTypeEnum, TerminationScenarioEnum
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.errors import UnexpectedStopError
from swo_aws_extension.flows.termination_detection import (
    calculate_relationship_end_date,
    get_loaded_active_handshakes,
    load_active_handshakes,
    select_active_service_period,
)

NOW = dt.datetime.fromisoformat("2025-06-10T10:00:00+00:00")
FIXED = ServicePeriodTypeEnum.FIXED_COMMITMENT_PERIOD
NOTICE = ServicePeriodTypeEnum.MINIMUM_NOTICE_PERIOD
JUNE_END = dt.datetime.fromisoformat("2025-06-30T23:59:59.999000+00:00")
AUGUST_END = dt.datetime.fromisoformat("2025-08-31T23:59:59.999000+00:00")
SEPTEMBER_END = dt.datetime.fromisoformat("2025-09-30T23:59:59.999000+00:00")


def _build_handshake(handshake_id, period_type, end_date=None, minimum_notice_days=None):
    detail = {"servicePeriodType": period_type.value}
    if end_date:
        detail["endDate"] = end_date
    if minimum_notice_days:
        detail["minimumNoticeDays"] = minimum_notice_days
    return MappingProxyType({
        "id": handshake_id,
        "status": "ACCEPTED",
        "detail": {"startServicePeriodHandshakeDetail": detail},
    })


NOTICE_HANDSHAKE = _build_handshake("hs-notice", NOTICE, minimum_notice_days="60")
LONG_NOTICE_HANDSHAKE = _build_handshake("hs-long-notice", NOTICE, minimum_notice_days="90")
NOTICE_WITHOUT_DAYS_HANDSHAKE = _build_handshake("hs-no-days", NOTICE)
FIXED_HANDSHAKE = _build_handshake(
    "hs-fixed", FIXED, end_date=dt.datetime.fromisoformat("2026-01-01T00:00:00+00:00")
)
LATER_FIXED_HANDSHAKE = _build_handshake(
    "hs-later-fixed", FIXED, end_date=dt.datetime.fromisoformat("2026-03-01T00:00:00+00:00")
)


@pytest.fixture
def build_context(order_factory, fulfillment_parameters_factory, mocker):
    def factory(relationship_id="rel-1", handshakes=()):
        order = order_factory(
            fulfillment_parameters=fulfillment_parameters_factory(
                relationship_id=relationship_id, channel_handshake_id="hs-notice"
            )
        )
        context = InitialAWSContext.from_order_data(order)
        context.aws_apn_client = mocker.Mock()
        context.aws_apn_client.get_channel_handshakes_by_resource.return_value = [
            dict(handshake) for handshake in handshakes
        ]
        return context

    return factory


EXPIRED_FIXED_HANDSHAKE = _build_handshake(
    "hs-expired-fixed", FIXED, end_date=dt.datetime.fromisoformat("2025-01-01T00:00:00+00:00")
)
PENDING_NOTICE_HANDSHAKE = MappingProxyType({**NOTICE_HANDSHAKE, "status": "PENDING"})


def test_load_active_handshakes(build_context):
    context = build_context(
        handshakes=[
            NOTICE_HANDSHAKE,
            FIXED_HANDSHAKE,
            EXPIRED_FIXED_HANDSHAKE,
            PENDING_NOTICE_HANDSHAKE,
        ]
    )

    result = load_active_handshakes(context, NOW)

    assert result == [dict(NOTICE_HANDSHAKE), dict(FIXED_HANDSHAKE)]


def test_load_active_handshakes_without_relationship(build_context):
    context = build_context(relationship_id="", handshakes=[NOTICE_HANDSHAKE])

    result = load_active_handshakes(context, NOW)

    assert result == []


def test_load_active_handshakes_error(build_context, caplog):
    context = build_context()
    context.aws_apn_client.get_channel_handshakes_by_resource.side_effect = AWSError("boom")
    caplog.set_level(logging.ERROR)

    with pytest.raises(UnexpectedStopError):
        load_active_handshakes(context, NOW)

    assert caplog.records[-1].exc_info is not None


def test_get_loaded_active_handshakes(build_context):
    context = build_context()
    context.active_handshakes = [dict(NOTICE_HANDSHAKE)]

    result = get_loaded_active_handshakes(context)

    assert result == [dict(NOTICE_HANDSHAKE)]


def test_get_loaded_active_handshakes_not_loaded(build_context, caplog):
    context = build_context()
    caplog.set_level(logging.ERROR)

    with pytest.raises(UnexpectedStopError, match="not loaded"):
        get_loaded_active_handshakes(context)

    assert caplog.records[-1].levelno == logging.ERROR


@pytest.mark.parametrize(
    ("handshakes", "period_type"),
    [
        ([NOTICE_HANDSHAKE], FIXED),
        ([FIXED_HANDSHAKE], NOTICE),
        ([], FIXED),
    ],
)
def test_select_active_service_period_none(handshakes, period_type):
    result = select_active_service_period("ORD-1", handshakes, NOW, period_type)

    assert result is None


@pytest.mark.parametrize(
    ("handshakes", "period_type", "expected"),
    [
        ([FIXED_HANDSHAKE, LATER_FIXED_HANDSHAKE], FIXED, "hs-later-fixed"),
        ([LONG_NOTICE_HANDSHAKE, NOTICE_HANDSHAKE], NOTICE, "hs-long-notice"),
    ],
)
def test_select_active_service_period_several_active(caplog, handshakes, period_type, expected):
    with caplog.at_level(logging.INFO):
        result = select_active_service_period("ORD-1", handshakes, NOW, period_type)

    assert (result.handshake_id, f"Using {expected}." in caplog.text) == (expected, True)


@pytest.mark.parametrize(
    ("handshakes", "expected"),
    [
        ([], (JUNE_END, TerminationScenarioEnum.NO_COMMITMENT)),
        ([NOTICE_HANDSHAKE], (AUGUST_END, TerminationScenarioEnum.NOTICE_PERIOD)),
        (
            [NOTICE_HANDSHAKE, LONG_NOTICE_HANDSHAKE],
            (SEPTEMBER_END, TerminationScenarioEnum.NOTICE_PERIOD),
        ),
    ],
)
def test_calculate_relationship_end_date(handshakes, expected):
    result = calculate_relationship_end_date("ORD-1", handshakes, NOW)

    assert result == expected


def test_calculate_relationship_end_date_without_notice_days():
    handshakes = [NOTICE_WITHOUT_DAYS_HANDSHAKE]

    with pytest.raises(UnexpectedStopError, match="no minimum notice days"):
        calculate_relationship_end_date("ORD-1", handshakes, NOW)


@pytest.mark.parametrize(
    "handshakes",
    [
        [FIXED_HANDSHAKE],
        [NOTICE_HANDSHAKE, FIXED_HANDSHAKE],
    ],
)
def test_calculate_relationship_end_date_fixed_commitment(handshakes):
    with pytest.raises(UnexpectedStopError, match="1 year commitment"):
        calculate_relationship_end_date("ORD-1", handshakes, NOW)
