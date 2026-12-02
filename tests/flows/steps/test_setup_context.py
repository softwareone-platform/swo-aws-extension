from types import MappingProxyType

import botocore
import pytest
from mpt_extension_sdk.flows.pipeline import Step
from mpt_extension_sdk.mpt_http.base import MPTClient

from swo_aws_extension.aws.errors import AWSError
from swo_aws_extension.constants import (
    AccountTypesEnum,
    ChannelHandshakeStatusEnum,
    FulfillmentParametersEnum,
    MigrationOrderEnum,
    OrderParametersEnum,
    OrderProcessingTemplateEnum,
    PhasesEnum,
    ServicePeriodTypeEnum,
    TerminationPhasesEnum,
)
from swo_aws_extension.flows.order import PurchaseContext
from swo_aws_extension.flows.steps.setup_context import SetupContext
from swo_aws_extension.parameters import (
    get_fulfillment_parameter,
    get_mpa_account_id,
    get_ordering_parameter,
    get_phase,
    get_termination_phase,
)


def test_setup_context_with_pma(
    mocker,
    config,
    aws_client_factory,
    order_factory,
    fulfillment_parameters_factory,
    product_parameters_factory,
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    aws_client_mock = mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    mocker.patch("swo_aws_extension.flows.steps.setup_context.update_processing_template")
    order = order_factory()
    updated_order = order_factory(
        fulfillment_parameters=fulfillment_parameters_factory(
            phase=PhasesEnum.CREATE_NEW_AWS_ENVIRONMENT.value,
        ),
    )
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_order",
        return_value=updated_order,
    )
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context._paginated",
        return_value=product_parameters_factory(),
    )
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    assert aws_client_mock.call_count == 2
    aws_client_mock.assert_any_call(config, context.pm_account_id, config.management_role_name)
    aws_client_mock.assert_any_call(config, config.apn_account_id, config.apn_role_name)


def test_setup_context_without_pma_exception(
    mocker,
    config,
    aws_client_factory,
    order_factory,
    fulfillment_parameters_factory,
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    order = order_factory(authorization_external_id="")
    notify_mock = mocker.patch(
        "swo_aws_extension.flows.steps.base.notify_one_time_error", spec=True
    )
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    next_step_mock.assert_not_called()
    notify_mock.assert_called_once_with(
        "Setup context",
        "SetupContextError - PMA account is required to setup AWS Client in context",
    )


def test_setup_context_invalid_aws_credentials(
    mocker,
    config,
    aws_client_factory,
    order_factory,
    fulfillment_parameters_factory,
    product_parameters_factory,
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    _, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    error_response = {
        "Error": {
            "Code": "InvalidIdentityToken",
            "Message": "No OpenIDConnect provider found in your account for https://sts.windows.net/0001/",
        }
    }
    mock_client.get_caller_identity.side_effect = botocore.exceptions.ClientError(
        error_response, "get_caller_identity"
    )
    one_time_notification_mock = mocker.patch(
        "swo_aws_extension.flows.steps.base.notify_one_time_error",
    )
    mocker.patch("swo_aws_extension.flows.steps.setup_context.update_processing_template")
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context._paginated",
        return_value=product_parameters_factory(),
    )
    order = order_factory()
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    next_step_mock.assert_not_called()
    assert "failing to provide valid AWS credentials" in one_time_notification_mock.call_args[0][1]


def test_setup_context_invalid_apn_credentials(
    mocker, config, order_factory, product_parameters_factory
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    aws_client_mock = mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.AWSClient",
    )
    aws_client_mock.side_effect = [
        mocker.MagicMock(),
        AWSError("Invalid credentials for APN account"),
    ]
    one_time_notification_mock = mocker.patch(
        "swo_aws_extension.flows.steps.base.notify_one_time_error",
    )
    mocker.patch("swo_aws_extension.flows.steps.setup_context.update_processing_template")
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context._paginated",
        return_value=product_parameters_factory(),
    )
    order = order_factory()
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    next_step_mock.assert_not_called()
    assert f"APN Account {config.apn_account_id}" in one_time_notification_mock.call_args[0][0]
    assert config.apn_role_name in one_time_notification_mock.call_args[0][1]


def test_init_template_new_account(
    mocker, config, order_factory, fulfillment_parameters_factory, order_parameters_factory
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    update_template_mock = mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_processing_template"
    )
    order = order_factory(
        order_type="Purchase",
        order_parameters=order_parameters_factory(
            account_type=AccountTypesEnum.NEW_AWS_ENVIRONMENT
        ),
        fulfillment_parameters=fulfillment_parameters_factory(
            phase=PhasesEnum.CREATE_NEW_AWS_ENVIRONMENT.value,
        ),
    )
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_order",
        return_value=order,
    )
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    update_template_mock.assert_called_once_with(
        mpt_client_mock, context, OrderProcessingTemplateEnum.NEW_ACCOUNT
    )


def test_init_template_migration(
    mocker, config, order_factory, fulfillment_parameters_factory, order_parameters_factory
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    update_template_mock = mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_processing_template"
    )
    order = order_factory(
        order_type="Purchase",
        order_parameters=order_parameters_factory(
            account_type=AccountTypesEnum.EXISTING_AWS_ENVIRONMENT,
            migration=MigrationOrderEnum.YES.value,
        ),
        fulfillment_parameters=fulfillment_parameters_factory(
            phase=PhasesEnum.CREATE_BILLING_TRANSFER_INVITATION.value,
        ),
    )
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_order",
        return_value=order,
    )
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    update_template_mock.assert_called_once_with(
        mpt_client_mock, context, OrderProcessingTemplateEnum.MIGRATION
    )


def test_init_template_existing_account(
    mocker, config, order_factory, fulfillment_parameters_factory, order_parameters_factory
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    update_template_mock = mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_processing_template"
    )
    order = order_factory(
        order_type="Purchase",
        order_parameters=order_parameters_factory(
            account_type=AccountTypesEnum.EXISTING_AWS_ENVIRONMENT.value,
        ),
        fulfillment_parameters=fulfillment_parameters_factory(
            phase=PhasesEnum.CREATE_BILLING_TRANSFER_INVITATION.value,
        ),
    )
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_order",
        return_value=order,
    )
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    update_template_mock.assert_called_once_with(
        mpt_client_mock, context, OrderProcessingTemplateEnum.EXISTING_ACCOUNT
    )


def test_init_template_terminate(mocker, config, order_factory, fulfillment_parameters_factory):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    update_template_mock = mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_processing_template"
    )
    order = order_factory(
        order_type="Termination",
        fulfillment_parameters=fulfillment_parameters_factory(
            phase=PhasesEnum.COMPLETED.value,
        ),
    )
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_order",
        return_value=order,
    )
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    update_template_mock.assert_called_once_with(
        mpt_client_mock, context, OrderProcessingTemplateEnum.TERMINATE
    )


def test_init_template_notify_when_no_phase(
    mocker,
    config,
    order_factory,
    fulfillment_parameters_factory,
    order_parameters_factory,
    product_parameters_factory,
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    update_template_mock = mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_processing_template"
    )
    order = order_factory(
        order_type="Purchase",
        order_parameters=order_parameters_factory(
            account_type=AccountTypesEnum.NEW_AWS_ENVIRONMENT
        ),
        fulfillment_parameters=fulfillment_parameters_factory(
            phase="",
        ),
    )
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_order",
        return_value=order,
    )
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context._paginated",
        return_value=product_parameters_factory(),
    )
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    update_template_mock.assert_called_once_with(
        mpt_client_mock, context, OrderProcessingTemplateEnum.NEW_ACCOUNT
    )


def test_init_template_skipped_when_same(
    mocker,
    config,
    order_factory,
    fulfillment_parameters_factory,
    order_parameters_factory,
    template_factory,
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    update_template_mock = mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_processing_template"
    )
    template = template_factory(name=OrderProcessingTemplateEnum.EXISTING_ACCOUNT.value)
    order = order_factory(
        order_type="Purchase",
        order_parameters=order_parameters_factory(
            account_type=AccountTypesEnum.EXISTING_AWS_ENVIRONMENT.value
        ),
        template=template,
        fulfillment_parameters=fulfillment_parameters_factory(
            phase=PhasesEnum.CREATE_NEW_AWS_ENVIRONMENT.value,
        ),
    )
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_order",
        return_value=order,
    )
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    update_template_mock.assert_not_called()


def test_init_parameter_default_values_sets_fulfillment_defaults(
    mocker, config, order_factory, fulfillment_parameters_factory, product_parameters_factory
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    mocker.patch("swo_aws_extension.flows.steps.setup_context.update_processing_template")
    mocked_paginated = mocker.patch(
        "swo_aws_extension.flows.steps.setup_context._paginated",
        return_value=product_parameters_factory(),
    )
    fulfillment_parameters = fulfillment_parameters_factory(
        phase="",
        customer_roles_deployed="",
        channel_handshake_approved="",
    )
    fulfillment_parameters.extend([
        {"externalId": FulfillmentParametersEnum.SERVICE_DISCOUNT.value, "value": ""},
        {"externalId": FulfillmentParametersEnum.SUPPORT_DISCOUNT.value, "value": ""},
        {"externalId": FulfillmentParametersEnum.PLS_DISCOUNT.value, "value": ""},
    ])
    order = order_factory(fulfillment_parameters=fulfillment_parameters)
    context = PurchaseContext.from_order_data(order)
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_order",
        side_effect=lambda *_args, **kwargs: {**context.order, "parameters": kwargs["parameters"]},
    )
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    mocked_paginated.assert_called_once_with(
        mpt_client_mock, f"catalog/products/{context.product_id}/parameters?phase=Fulfillment"
    )
    next_step_mock.assert_called_once_with(mpt_client_mock, context)
    assert (
        get_fulfillment_parameter(
            FulfillmentParametersEnum.SERVICE_DISCOUNT.value, context.order
        ).get("value")
        == "5"
    )
    assert (
        get_fulfillment_parameter(
            FulfillmentParametersEnum.SUPPORT_DISCOUNT.value, context.order
        ).get("value")
        == "5"
    )
    assert (
        get_fulfillment_parameter(FulfillmentParametersEnum.PLS_DISCOUNT.value, context.order).get(
            "value"
        )
        == "7"
    )
    assert (
        get_fulfillment_parameter(
            FulfillmentParametersEnum.CUSTOMER_ROLES_DEPLOYED.value, context.order
        ).get("value")
        == "no"
    )
    assert (
        get_fulfillment_parameter(
            FulfillmentParametersEnum.CHANNEL_HANDSHAKE_APPROVED.value, context.order
        ).get("value")
        == "no"
    )


def test_init_parameter_default_values_skipped_when_phase_is_informed(
    mocker, config, order_factory, fulfillment_parameters_factory, product_parameters_factory
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    mocker.patch("swo_aws_extension.flows.steps.setup_context.update_processing_template")
    mocked_paginated = mocker.patch(
        "swo_aws_extension.flows.steps.setup_context._paginated",
        return_value=product_parameters_factory(),
    )
    fulfillment_parameters = fulfillment_parameters_factory(
        phase=PhasesEnum.CREATE_NEW_AWS_ENVIRONMENT.value,
        customer_roles_deployed="",
        channel_handshake_approved="",
    )
    fulfillment_parameters.extend([
        {"externalId": FulfillmentParametersEnum.SERVICE_DISCOUNT.value, "value": ""},
        {"externalId": FulfillmentParametersEnum.SUPPORT_DISCOUNT.value, "value": ""},
        {"externalId": FulfillmentParametersEnum.PLS_DISCOUNT.value, "value": ""},
    ])
    order = order_factory(fulfillment_parameters=fulfillment_parameters)
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    mocked_paginated.assert_not_called()
    next_step_mock.assert_called_once_with(mpt_client_mock, context)
    assert not get_fulfillment_parameter(
        FulfillmentParametersEnum.SERVICE_DISCOUNT.value, context.order
    ).get("value")
    assert not get_fulfillment_parameter(
        FulfillmentParametersEnum.SUPPORT_DISCOUNT.value, context.order
    ).get("value")
    assert not get_fulfillment_parameter(
        FulfillmentParametersEnum.PLS_DISCOUNT.value, context.order
    ).get("value")
    assert not get_fulfillment_parameter(
        FulfillmentParametersEnum.CUSTOMER_ROLES_DEPLOYED.value, context.order
    ).get("value")
    assert not get_fulfillment_parameter(
        FulfillmentParametersEnum.CHANNEL_HANDSHAKE_APPROVED.value, context.order
    ).get("value")


def test_strip_whitespace_from_mpa_account(
    mocker,
    config,
    order_factory,
    order_parameters_factory,
    fulfillment_parameters_factory,
    product_parameters_factory,
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    mocker.patch("swo_aws_extension.flows.steps.setup_context.update_processing_template")
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context._paginated",
        return_value=product_parameters_factory(),
    )
    order = order_factory(
        order_parameters=order_parameters_factory(mpa_id="  651706759263  "),
        fulfillment_parameters=fulfillment_parameters_factory(phase=""),
    )
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_order",
        side_effect=lambda *_args, **kwargs: {**order, "parameters": kwargs["parameters"]},
    )
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    assert get_mpa_account_id(context.order) == "651706759263"


def test_reset_ordering_parameter_error_on_master_payer_id(
    mocker,
    config,
    order_factory,
    fulfillment_parameters_factory,
    product_parameters_factory,
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    mocker.patch("swo_aws_extension.flows.steps.setup_context.update_processing_template")
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context._paginated",
        return_value=product_parameters_factory(),
    )
    order = order_factory(
        fulfillment_parameters=fulfillment_parameters_factory(phase=""),
    )
    mpa_external_id = OrderParametersEnum.MASTER_PAYER_ACCOUNT_ID.value
    get_ordering_parameter(mpa_external_id, order)["error"] = "Some validation error"
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_order",
        side_effect=lambda *_args, **kwargs: {**order, "parameters": kwargs["parameters"]},
    )
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    assert get_ordering_parameter(mpa_external_id, context.order)["error"] is None
    next_step_mock.assert_called_once_with(mpt_client_mock, context)


@pytest.mark.parametrize(
    ("termination_phase", "expected_termination_phase", "expected_updates"),
    [
        ("", TerminationPhasesEnum.PROCESS_FIXED_COMMITMENT, 1),
        (
            TerminationPhasesEnum.WAIT_RELATIONSHIP_END.value,
            TerminationPhasesEnum.WAIT_RELATIONSHIP_END,
            0,
        ),
    ],
)
def test_init_termination_phase(
    mocker,
    config,
    order_factory,
    fulfillment_parameters_factory,
    termination_phase,
    expected_termination_phase,
    expected_updates,
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    mocker.patch("swo_aws_extension.flows.steps.setup_context.update_processing_template")
    order = order_factory(
        order_type="Termination",
        fulfillment_parameters=fulfillment_parameters_factory(
            phase=PhasesEnum.COMPLETED.value, termination_phase=termination_phase
        ),
    )
    update_order_mock = mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_order",
        side_effect=lambda _client, _order_id, **kwargs: {**order, **kwargs},
    )
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    assert (
        get_termination_phase(context.order),
        get_phase(context.order),
        update_order_mock.call_count,
    ) == (expected_termination_phase, PhasesEnum.COMPLETED, expected_updates)


def test_termination_phase_parameter_missing(
    mocker, config, order_factory, fulfillment_parameters_factory
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    update_order_mock = mocker.patch("swo_aws_extension.flows.steps.setup_context.update_order")
    notify_mock = mocker.patch("swo_aws_extension.flows.steps.base.notify_one_time_error")
    fulfillment_parameters = [
        parameter
        for parameter in fulfillment_parameters_factory(phase=PhasesEnum.COMPLETED.value)
        if parameter["externalId"] != FulfillmentParametersEnum.TERMINATION_PHASE.value
    ]
    order = order_factory(order_type="Termination", fulfillment_parameters=fulfillment_parameters)
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    assert (
        notify_mock.call_args.args[0],
        update_order_mock.call_count,
        next_step_mock.call_count,
    ) == ("Termination phase parameter missing", 0, 0)


def test_init_template_skipped_for_change_order(
    mocker, config, order_factory, fulfillment_parameters_factory
):
    mpt_client_mock = mocker.MagicMock(spec=MPTClient)
    next_step_mock = mocker.MagicMock(spec=Step)
    mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    update_template_mock = mocker.patch(
        "swo_aws_extension.flows.steps.setup_context.update_processing_template"
    )
    order = order_factory(
        order_type="Change",
        fulfillment_parameters=fulfillment_parameters_factory(phase=PhasesEnum.COMPLETED.value),
    )
    context = PurchaseContext.from_order_data(order)
    step = SetupContext(config)

    step(mpt_client_mock, context, next_step_mock)  # act

    update_template_mock.assert_not_called()


ACTIVE_NOTICE_HANDSHAKE = MappingProxyType({
    "id": "ch-notice",
    "status": ChannelHandshakeStatusEnum.ACCEPTED.value,
    "detail": {
        "startServicePeriodHandshakeDetail": {
            "servicePeriodType": ServicePeriodTypeEnum.MINIMUM_NOTICE_PERIOD.value,
            "minimumNoticeDays": "90",
        }
    },
})
PENDING_NOTICE_HANDSHAKE = MappingProxyType({**ACTIVE_NOTICE_HANDSHAKE, "status": "PENDING"})


@pytest.fixture
def build_handshakes_context(mocker, order_factory, fulfillment_parameters_factory):
    def factory(order_type="Termination", relationship_end_date=""):
        mocker.patch("swo_aws_extension.flows.steps.setup_context.update_processing_template")
        mocker.patch("swo_aws_extension.flows.steps.setup_context.update_order")
        order = order_factory(
            order_type=order_type,
            fulfillment_parameters=fulfillment_parameters_factory(
                phase=PhasesEnum.COMPLETED.value,
                termination_phase=TerminationPhasesEnum.PROCESS_FIXED_COMMITMENT.value,
                relationship_id="rel-123456",
                relationship_end_date=relationship_end_date,
            ),
        )
        return PurchaseContext.from_order_data(order)

    return factory


@pytest.fixture
def mock_apn_client(mocker):
    aws_client_mock = mocker.patch("swo_aws_extension.flows.steps.setup_context.AWSClient")
    apn_client = aws_client_mock.return_value
    apn_client.get_channel_handshakes_by_resource.return_value = [
        dict(ACTIVE_NOTICE_HANDSHAKE),
        dict(PENDING_NOTICE_HANDSHAKE),
    ]
    return apn_client


def test_setup_context_loads_active_handshakes(
    mocker, config, build_handshakes_context, mock_apn_client
):
    context = build_handshakes_context()

    SetupContext(config).process(mocker.MagicMock(spec=MPTClient), context)  # act

    assert context.active_handshakes == [dict(ACTIVE_NOTICE_HANDSHAKE)]
    mock_apn_client.get_channel_handshakes_by_resource.assert_called_once_with("rel-123456")


@pytest.mark.parametrize(
    ("order_type", "relationship_end_date"),
    [
        ("Termination", "2025-08-31T23:59:59+00:00"),
        ("Purchase", ""),
    ],
)
def test_setup_context_skips_active_handshakes(
    mocker, config, build_handshakes_context, mock_apn_client, order_type, relationship_end_date
):
    context = build_handshakes_context(order_type, relationship_end_date)
    mocker.patch(
        "swo_aws_extension.flows.steps.setup_context._paginated",
        return_value=[],
    )

    SetupContext(config).process(mocker.MagicMock(spec=MPTClient), context)  # act

    assert (
        context.active_handshakes,
        mock_apn_client.get_channel_handshakes_by_resource.called,
    ) == (None, False)


def test_setup_context_active_handshakes_error(
    mocker, config, build_handshakes_context, mock_apn_client
):
    mock_apn_client.get_channel_handshakes_by_resource.side_effect = AWSError("boom")
    notify_mock = mocker.patch("swo_aws_extension.flows.steps.base.notify_one_time_error")
    next_step_mock = mocker.MagicMock(spec=Step)
    context = build_handshakes_context()
    step = SetupContext(config)

    step(mocker.MagicMock(spec=MPTClient), context, next_step_mock)  # act

    assert (
        notify_mock.call_args.args[0],
        context.active_handshakes,
        next_step_mock.call_count,
    ) == ("List channel handshakes", None, 0)
