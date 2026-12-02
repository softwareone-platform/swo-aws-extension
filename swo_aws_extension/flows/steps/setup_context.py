import datetime as dt
import logging
from typing import override

from mpt_extension_sdk.mpt_http.base import MPTClient
from mpt_extension_sdk.mpt_http.mpt import (
    _paginated,  # ruff:ignore[import-private-name]
    update_order,
)

from swo_aws_extension.aws.client import AWSClient
from swo_aws_extension.aws.errors import AWSError
from swo_aws_extension.config import Config
from swo_aws_extension.constants import (
    FulfillmentParametersEnum,
    OrderProcessingTemplateEnum,
    PhasesEnum,
    TerminationPhasesEnum,
)
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.order_utils import (
    strip_whitespace_from_mpa_account,
    update_processing_template,
)
from swo_aws_extension.flows.steps.base import BasePhaseStep
from swo_aws_extension.flows.steps.errors import ConfigurationStepError, UnexpectedStopError
from swo_aws_extension.flows.termination_detection import load_active_handshakes
from swo_aws_extension.parameters import (
    get_phase,
    get_relationship_end_date,
    get_termination_phase,
    has_fulfillment_parameter,
    reset_ordering_parameters_error,
    set_fulfillment_parameter_value,
    set_phase,
    set_termination_phase,
)

logger = logging.getLogger(__name__)


def _check_termination_phase_parameter(context: InitialAWSContext) -> None:
    # Without the parameter the phase cannot be stored, and every step skips the order.
    if not has_fulfillment_parameter(context.order, FulfillmentParametersEnum.TERMINATION_PHASE):
        raise UnexpectedStopError(
            "Termination phase parameter missing",
            f"{context.order_id} - The order has no terminationPhase parameter. Run the"
            f" termination parameters migration before the order starts the termination.",
        )


def _load_active_handshakes(context: InitialAWSContext) -> None:
    # The termination detection runs only before the end date is stored.
    if context.is_termination_order() and not get_relationship_end_date(context.order):
        context.active_handshakes = load_active_handshakes(context, dt.datetime.now(dt.UTC))


class SetupContext(BasePhaseStep):
    """Initial setup context step."""

    def __init__(self, config: Config) -> None:
        self._config = config

    @override
    def pre_step(self, context: InitialAWSContext) -> None:
        if not context.pm_account_id:
            raise ConfigurationStepError(
                "Setup context",
                "SetupContextError - PMA account is required to setup AWS Client in context",
            )

    @override
    def process(self, client: MPTClient, context: InitialAWSContext) -> None:
        if context.is_termination_order():
            _check_termination_phase_parameter(context)
        self._init_processing_template(client, context)
        self._init_parameter_default_values(client, context)
        context.order = reset_ordering_parameters_error(context.order)
        context.order = strip_whitespace_from_mpa_account(context.order)
        try:
            context.aws_client = AWSClient(
                self._config, context.pm_account_id, self._config.management_role_name
            )
        except AWSError as error:
            raise UnexpectedStopError(
                f"Program Management Account {context.pm_account_id} failed to retrieve "
                f"credentials",
                f"The Program Management Account {context.pm_account_id} is failing "
                f"to provide valid AWS credentials with error: {error!s}. Please verify that "
                f"the account ID is correct",
            ) from error
        apn_account_id = self._config.apn_account_id
        apn_role_name = self._config.apn_role_name
        try:
            context.aws_apn_client = AWSClient(self._config, apn_account_id, apn_role_name)
        except AWSError as error:
            raise UnexpectedStopError(
                f"APN Account {apn_account_id} failed to retrieve credentials",
                f"The APN Account {apn_account_id} is failing to provide valid "
                f"AWS credentials with error: {error!s}. Please verify that role "
                f"{apn_role_name} is created",
            ) from error
        _load_active_handshakes(context)
        logger.info("%s - Next - SetupContext completed successfully", context.order_id)

    @override
    def post_step(self, client: MPTClient, context: InitialAWSContext) -> None:
        if context.is_termination_order():
            self._init_termination_phase(client, context)
            return
        phase = get_phase(context.order)
        if not phase:
            next_phase = (
                PhasesEnum.CREATE_NEW_AWS_ENVIRONMENT
                if context.is_type_new_aws_environment()
                else PhasesEnum.CREATE_BILLING_TRANSFER_INVITATION
            )
            context.order = set_phase(context.order, next_phase)
            context.order = update_order(
                client, context.order_id, parameters=context.order["parameters"]
            )

    def _init_termination_phase(self, client: MPTClient, context: InitialAWSContext) -> None:
        if get_termination_phase(context.order):
            return
        context.order = set_termination_phase(
            context.order, TerminationPhasesEnum.PROCESS_FIXED_COMMITMENT
        )
        context.order = update_order(
            client, context.order_id, parameters=context.order["parameters"]
        )

    def _init_processing_template(self, client: MPTClient, context: InitialAWSContext) -> None:
        template_name = ""
        if context.is_purchase_order():
            if context.is_migration_order():
                template_name = OrderProcessingTemplateEnum.MIGRATION
            elif context.is_type_new_aws_environment():
                template_name = OrderProcessingTemplateEnum.NEW_ACCOUNT
            else:
                template_name = OrderProcessingTemplateEnum.EXISTING_ACCOUNT
        elif context.is_termination_order():
            template_name = OrderProcessingTemplateEnum.TERMINATE

        if template_name and context.template["name"] != template_name:
            update_processing_template(client, context, template_name)

    def _init_parameter_default_values(self, client: MPTClient, context: InitialAWSContext) -> None:
        phase = get_phase(context.order)
        if phase:
            return

        # TODO: SDK candidate
        product_parameters = _paginated(
            client, f"catalog/products/{context.product_id}/parameters?phase=Fulfillment"
        )

        for parameter in product_parameters:
            if parameter.get("options", {}).get("defaultValue", None):
                context.order = set_fulfillment_parameter_value(
                    context.order,
                    parameter.get("externalId"),
                    parameter.get("options", {}).get("defaultValue"),
                )
