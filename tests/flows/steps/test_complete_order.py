import pytest

from swo_aws_extension.constants import (
    MigrationOrderEnum,
    OrderCompletedTemplate,
    PhasesEnum,
)
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.complete_order import (
    CompleteOrder,
    get_completed_template,
)
from swo_aws_extension.flows.steps.errors import SkipStepError


@pytest.fixture
def initial_context(order_factory):
    def factory(order=None):
        if order is None:
            order = order_factory()
        return InitialAWSContext.from_order_data(order)

    return factory


def test_complete_order_pre_step_skips(
    order_factory, fulfillment_parameters_factory, initial_context, config
):
    order = order_factory(
        fulfillment_parameters=fulfillment_parameters_factory(
            phase=PhasesEnum.CREATE_NEW_AWS_ENVIRONMENT.value
        )
    )
    context = initial_context(order)
    step = CompleteOrder(config)

    with pytest.raises(SkipStepError):
        step.pre_step(context)


def test_complete_order_pre_step_proceeds(
    order_factory, fulfillment_parameters_factory, initial_context, config
):
    order = order_factory(
        fulfillment_parameters=fulfillment_parameters_factory(phase=PhasesEnum.COMPLETED.value)
    )
    context = initial_context(order)
    step = CompleteOrder(config)

    step.pre_step(context)  # act

    assert context.order is not None


def test_complete_order_process_completed(
    mocker, order_factory, order_parameters_factory, mpt_client, initial_context, config
):
    order = order_factory()
    mock_switch = mocker.patch(
        "swo_aws_extension.flows.steps.complete_order.switch_order_status_to_complete"
    )
    mocker.patch("swo_aws_extension.flows.steps.complete_order.update_agreement")
    context = initial_context(order)
    step = CompleteOrder(config)

    step.process(mpt_client, context)  # act

    mock_switch.assert_called_once_with(mpt_client, context, OrderCompletedTemplate.PURCHASE)


def test_complete_order_process_migration_uses_migration_template(
    mocker, order_factory, order_parameters_factory, mpt_client, initial_context, config
):
    order = order_factory(
        order_parameters=order_parameters_factory(migration=MigrationOrderEnum.YES.value)
    )
    mock_switch = mocker.patch(
        "swo_aws_extension.flows.steps.complete_order.switch_order_status_to_complete"
    )
    mock_update_agreement = mocker.patch(
        "swo_aws_extension.flows.steps.complete_order.update_agreement"
    )
    context = initial_context(order)
    agreement_id = context.agreement["id"]
    step = CompleteOrder(config)

    step.process(mpt_client, context)  # act

    mock_switch.assert_called_once_with(mpt_client, context, OrderCompletedTemplate.MIGRATION)
    mock_update_agreement.assert_called_once_with(
        mpt_client, agreement_id, externalIds={"vendor": "651706759263"}
    )


@pytest.mark.parametrize(
    ("migration", "expected"),
    [
        (MigrationOrderEnum.YES.value, OrderCompletedTemplate.MIGRATION),
        (MigrationOrderEnum.NO_MIGRATION.value, OrderCompletedTemplate.PURCHASE),
    ],
)
def test_get_completed_template(
    order_factory, order_parameters_factory, initial_context, migration, expected
):
    order = order_factory(order_parameters=order_parameters_factory(migration=migration))
    context = initial_context(order)

    result = get_completed_template(context)

    assert result == expected


def test_complete_order_post_step_logs(order_factory, mpt_client, caplog, initial_context, config):
    order = order_factory()
    context = initial_context(order)
    step = CompleteOrder(config)

    step.post_step(mpt_client, context)  # act

    assert (
        "ORD-0792-5000-2253-4210 - Completed - order has been completed successfully" in caplog.text
    )
