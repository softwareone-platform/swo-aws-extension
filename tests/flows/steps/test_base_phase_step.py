import pytest
from mpt_extension_sdk.flows.pipeline import Step
from mpt_extension_sdk.mpt_http.base import MPTClient

from swo_aws_extension.flows.order import InitialAWSContext, PurchaseContext
from swo_aws_extension.flows.steps.base import BasePhaseStep, BaseTerminationStep
from swo_aws_extension.flows.steps.errors import (
    AlreadyProcessedStepError,
    ConfigurationStepError,
    FailStepError,
    QueryStepError,
    ScheduleStepError,
    SkipStepError,
    UnexpectedStopError,
)


class DummyStep(BasePhaseStep):
    def __init__(self) -> None:
        self.pre_exc: Exception | None = None
        self.proc_exc: Exception | None = None

    def pre_step(self, context: InitialAWSContext) -> None:
        if self.pre_exc is not None:
            raise self.pre_exc

    def process(self, client: MPTClient, context: InitialAWSContext) -> None:
        if self.proc_exc is not None:
            raise self.proc_exc

    def post_step(self, client: MPTClient, context: InitialAWSContext) -> None:
        pass  # noqa: WPS420


@pytest.fixture
def initial_context(order_factory):
    order = order_factory()
    return PurchaseContext.from_order_data(order)


def _run_step(mocker, step: DummyStep, context: InitialAWSContext):
    client = mocker.MagicMock(spec=MPTClient)
    next_step = mocker.MagicMock(spec=Step)

    step(client, context, next_step)

    return client, next_step


def test_already_processed_error(mocker, initial_context, order_factory):
    step = DummyStep()
    step.pre_exc = AlreadyProcessedStepError("already processed")
    updated_order = order_factory()
    update_mock = mocker.patch(
        "swo_aws_extension.flows.steps.base.update_order",
        return_value=updated_order,
    )

    client, next_step = _run_step(mocker, step, initial_context)  # act

    next_step.assert_called_once()
    update_mock.assert_called_once_with(
        client,
        initial_context.order_id,
        parameters=initial_context.order["parameters"],
    )


def test_skip_step_error_calls_next_step(mocker, initial_context):
    step = DummyStep()
    step.pre_exc = SkipStepError("skip")

    _, next_step = _run_step(mocker, step, initial_context)  # act

    next_step.assert_called_once()


def test_configuration_error_stops_pipeline(mocker, initial_context):
    step = DummyStep()
    step.pre_exc = ConfigurationStepError("error", "cfg")
    notify_mock = mocker.patch(
        "swo_aws_extension.flows.steps.base.notify_one_time_error",
    )

    _, next_step = _run_step(mocker, step, initial_context)  # act

    next_step.assert_not_called()
    notify_mock.assert_called_once_with("error", "cfg")


def test_unexpected_stop_notifies_and_stops(mocker, initial_context):
    step = DummyStep()
    error = UnexpectedStopError("title", "message")
    step.proc_exc = error
    notify_mock = mocker.patch(
        "swo_aws_extension.flows.steps.base.notify_one_time_error",
    )

    _, next_step = _run_step(mocker, step, initial_context)  # act

    notify_mock.assert_called_once_with(error.title, error.message)
    next_step.assert_not_called()


def test_schedule_step_error_stops_pipeline(mocker, initial_context, caplog):
    step = DummyStep()
    step.proc_exc = ScheduleStepError("waiting for the end date")

    _, next_step = _run_step(mocker, step, initial_context)  # act

    next_step.assert_not_called()
    assert "waiting for the end date" in caplog.text


def test_query_step_error(mocker, initial_context):
    step = DummyStep()
    error = QueryStepError("msg", "template-id")
    step.proc_exc = error
    switch_mock = mocker.patch(
        "swo_aws_extension.flows.steps.base.switch_order_status_to_query",
    )

    client, next_step = _run_step(mocker, step, initial_context)  # act

    switch_mock.assert_called_once_with(client, initial_context, error.template_id)
    next_step.assert_not_called()


def test_fail_step_error(mocker, initial_context):
    step = DummyStep()
    error = FailStepError("Error_id", "Error")
    step.proc_exc = error
    switch_mock = mocker.patch(
        "swo_aws_extension.flows.steps.base.switch_order_status_to_failed",
    )

    client, next_step = _run_step(mocker, step, initial_context)  # act

    switch_mock.assert_called_once_with(
        client, initial_context, {"id": error.id, "message": error.message}
    )
    next_step.assert_not_called()


def test_post_step_and_next_step(mocker, initial_context):
    step = DummyStep()

    _, next_step = _run_step(mocker, step, initial_context)  # act

    next_step.assert_called_once()


class DummyTerminationStep(BaseTerminationStep):
    def process(self, client: MPTClient, context: InitialAWSContext) -> None:
        context.termination_scenario = "processed"


def test_termination_step_runs_process_and_next_step(mocker, initial_context, config):
    mock_update_order = mocker.patch(
        "swo_aws_extension.flows.steps.base.update_order", autospec=True
    )

    _client, next_step = _run_step(  # act
        mocker, DummyTerminationStep(config), initial_context
    )

    assert (
        initial_context.termination_scenario,
        next_step.call_count,
        mock_update_order.called,
    ) == ("processed", 1, False)
