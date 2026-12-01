import datetime as dt
import logging
from typing import override

from mpt_extension_sdk.mpt_http.base import MPTClient
from mpt_extension_sdk.mpt_http.mpt import update_order

from swo_aws_extension.aws.errors import AWSError
from swo_aws_extension.config import Config
from swo_aws_extension.constants import TerminationPhaseEnum, TerminationScenario
from swo_aws_extension.flows.order import TerminateContext
from swo_aws_extension.flows.steps.base import BasePhaseStep
from swo_aws_extension.flows.steps.errors import SkipStepError, UnexpectedStopError
from swo_aws_extension.flows.steps.termination.handshake_source import (
    HandshakeSource,
    list_relationship_handshakes,
)
from swo_aws_extension.flows.termination_scenario import (
    ChannelHandshakeNotFoundError,
    TerminationOrderParameters,
    detect_released_commitment_scenario,
    detect_scenario_from_transfer,
    detect_termination_scenario,
    get_termination_end_date,
    has_active_commitment,
)
from swo_aws_extension.parameters import (
    get_relationship_end_date,
    get_responsibility_transfer_id,
    get_termination_scenario,
    set_relationship_end_date,
    set_termination_phase,
    set_termination_scenario,
)
from swo_aws_extension.utils import date_parser

logger = logging.getLogger(__name__)

COMMITMENT_RECHECK_PHASES = frozenset((
    TerminationPhaseEnum.REQUEST_COMMITMENT_REMOVAL,
    TerminationPhaseEnum.WAIT_COMMITMENT_RELEASE,
))
WITHDRAWAL_RECHECK_PHASES = frozenset((
    TerminationPhaseEnum.REQUEST_COMMITMENT_REMOVAL,
    TerminationPhaseEnum.WAIT_COMMITMENT_RELEASE,
    TerminationPhaseEnum.SCHEDULE_WITHDRAWAL,
    TerminationPhaseEnum.CREATE_TERMINATION_TICKET,
    TerminationPhaseEnum.WAIT_CLEANUP_DATE,
))


class DetectTerminationScenario(BasePhaseStep):
    """Detects the termination scenario once and rechecks its allowed transitions.

    The step stores the scenario, the end date and the first termination phase on the order.
    Later runs load the stored scenario. Only two scenarios change after the detection: a
    released fixed commitment becomes no commitment, and a customer withdrawal follows AWS.
    """

    def __init__(
        self,
        config: Config,
        handshake_source: HandshakeSource = list_relationship_handshakes,
    ) -> None:
        self._config = config
        self._handshake_source = handshake_source

    @override
    def pre_step(self, context: TerminateContext) -> None:
        stored_scenario = get_termination_scenario(context.order)
        if not stored_scenario:
            return
        context.termination_scenario = TerminationScenario(stored_scenario)
        stored_end_date = get_relationship_end_date(context.order)
        context.termination_effective_date = (
            date_parser.to_utc(dt.datetime.fromisoformat(stored_end_date))
            if stored_end_date
            else None
        )
        if not _needs_recheck(context):
            raise SkipStepError(
                f"{context.order_id} - Next - Termination scenario '{stored_scenario}' already"
                f" detected"
            )

    @override
    def process(self, client: MPTClient, context: TerminateContext) -> None:
        now = dt.datetime.now(dt.UTC)
        if context.termination_scenario is None:
            self._detect(context, _get_transfer(context), now)
        elif context.termination_scenario == TerminationScenario.FIXED_COMMITMENT:
            self._recheck_commitment(context, now)
        else:
            self._recheck_withdrawal(context, now)

    @override
    def post_step(self, client: MPTClient, context: TerminateContext) -> None:
        context.order = update_order(
            client, context.order_id, parameters=context.order["parameters"]
        )
        logger.info(
            "%s - Next - Termination scenario is '%s' with end date %s",
            context.order_id,
            context.termination_scenario,
            context.termination_effective_date,
        )

    def _detect(self, context: TerminateContext, transfer: dict, now: dt.datetime) -> None:
        order_parameters = TerminationOrderParameters.from_order(context.order)
        scenario = detect_scenario_from_transfer(transfer, order_parameters)
        if scenario is None:
            handshakes = _call_aws(context, self._handshake_source)
            scenario = _detect_from_handshakes(transfer, handshakes, order_parameters, now)
        _store_scenario(
            context,
            scenario,
            get_termination_end_date(scenario, transfer, now),
            TerminationPhaseEnum.REQUEST_COMMITMENT_REMOVAL,
        )

    def _recheck_commitment(self, context: TerminateContext, now: dt.datetime) -> None:
        handshakes = _call_aws(context, self._handshake_source)
        if has_active_commitment(handshakes, now):
            logger.info("%s - Fixed commitment is still active", context.order_id)
            return
        order_parameters = TerminationOrderParameters.from_order(context.order)
        scenario = detect_released_commitment_scenario(handshakes, order_parameters)
        _log_released_commitment(context, scenario, order_parameters, handshakes)
        _store_scenario(
            context,
            scenario,
            get_termination_end_date(scenario, {}, now),
            TerminationPhaseEnum.SCHEDULE_WITHDRAWAL,
        )

    def _recheck_withdrawal(self, context: TerminateContext, now: dt.datetime) -> None:
        transfer = _get_transfer(context)
        scheduled_end = transfer.get("EndTimestamp")
        if not scheduled_end:
            logger.info(
                "%s - Customer withdrawal cancelled in AWS. Detecting the scenario again",
                context.order_id,
            )
            self._detect(context, transfer, now)
            return
        context.termination_effective_date = date_parser.to_utc(scheduled_end)
        context.order = set_relationship_end_date(
            context.order, context.termination_effective_date.isoformat()
        )


def _log_released_commitment(
    context: TerminateContext,
    scenario: TerminationScenario,
    order_parameters: TerminationOrderParameters,
    handshakes: list[dict],
) -> None:
    handshake_id = order_parameters.channel_handshake_id
    if scenario == TerminationScenario.NOTICE_PERIOD_SIGNED:
        logger.info(
            "%s - Fixed commitment released and the 90 day handshake %s is signed. Continuing"
            " with the signed notice period",
            context.order_id,
            handshake_id,
        )
    elif scenario == TerminationScenario.NOTICE_PERIOD_NOT_SIGNED:
        handshake = order_parameters.find_channel_handshake(handshakes) or {}
        logger.info(
            "%s - Fixed commitment released and the 90 day handshake %s is not signed"
            " (status %s). Continuing with the notice period not signed",
            context.order_id,
            handshake_id,
            handshake.get("status"),
        )
    elif handshake_id:
        logger.info(
            "%s - Fixed commitment released and the 90 day handshake %s is not found."
            " Continuing with no commitment",
            context.order_id,
            handshake_id,
        )
    else:
        logger.info(
            "%s - Fixed commitment released and the order has no 90 day handshake. Continuing"
            " with no commitment",
            context.order_id,
        )


def _detect_from_handshakes(
    transfer: dict,
    handshakes: list[dict],
    order_parameters: TerminationOrderParameters,
    now: dt.datetime,
) -> TerminationScenario:
    try:
        return detect_termination_scenario(transfer, handshakes, order_parameters, now)
    except ChannelHandshakeNotFoundError as error:
        raise UnexpectedStopError(
            "Channel handshake not found",
            f"Channel handshake {order_parameters.channel_handshake_id} does not exist for"
            f" relationship {order_parameters.relationship_id}.",
        ) from error


def _needs_recheck(context: TerminateContext) -> bool:
    if context.termination_scenario == TerminationScenario.FIXED_COMMITMENT:
        return context.termination_phase in COMMITMENT_RECHECK_PHASES
    if context.termination_scenario == TerminationScenario.CUSTOMER_WITHDRAWAL:
        return context.termination_phase in WITHDRAWAL_RECHECK_PHASES
    return False


def _get_transfer(context: TerminateContext) -> dict:
    transfer_id = get_responsibility_transfer_id(context.order)
    if not transfer_id:
        return {}
    response = _call_aws(
        context, lambda ctx: ctx.aws_client.get_responsibility_transfer_details(transfer_id)
    )
    return response.get("ResponsibilityTransfer", {})


def _call_aws(context: TerminateContext, aws_call):
    try:
        return aws_call(context)
    except AWSError as error:
        raise UnexpectedStopError(
            "Termination scenario detection",
            f"{context.order_id} - AWS call failed while detecting the termination scenario:"
            f" {error!s}",
        ) from error


def _store_scenario(
    context: TerminateContext,
    scenario: TerminationScenario,
    end_date: dt.datetime | None,
    phase: TerminationPhaseEnum,
) -> None:
    context.termination_scenario = scenario
    context.termination_effective_date = end_date
    context.order = set_termination_scenario(context.order, scenario)
    context.order = set_relationship_end_date(
        context.order, end_date.isoformat() if end_date else ""
    )
    context.order = set_termination_phase(context.order, phase)
