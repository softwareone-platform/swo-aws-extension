import pytest

from swo_aws_extension.flows.order import TerminateContext


@pytest.fixture
def terminate_context_factory(
    order_factory, fulfillment_parameters_factory, mock_aws_client, mock_aws_apn_client
):
    def factory(**fulfillment_values):
        fulfillment_values.setdefault("relationship_id", "rel-123456")
        fulfillment_values.setdefault("channel_handshake_id", "ch-notice")
        order = order_factory(
            order_type="Termination",
            fulfillment_parameters=fulfillment_parameters_factory(**fulfillment_values),
        )
        context = TerminateContext.from_order_data(order)
        context.aws_client = mock_aws_client
        context.aws_apn_client = mock_aws_apn_client
        return context

    return factory


@pytest.fixture
def mock_update_order(mocker):
    return mocker.patch(
        "swo_aws_extension.flows.steps.termination.phase.update_order",
        autospec=True,
        side_effect=lambda _client, order_id, **kwargs: {
            "id": order_id,
            "parameters": kwargs["parameters"],
        },
    )
