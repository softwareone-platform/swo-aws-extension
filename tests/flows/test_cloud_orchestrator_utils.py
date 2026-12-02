import pytest

from swo_aws_extension.constants import (
    CLOUD_ORCHESTRATOR_ONBOARDING_TYPE,
    DEFAULT_SCU,
    DeploymentStatusEnum,
    SupportTypesEnum,
)
from swo_aws_extension.flows.cloud_orchestrator_utils import (
    check_onboard_status,
    get_feature_version_onboard_request,
    get_offboard_request,
    offboard,
    onboard,
    upgrade,
)
from swo_aws_extension.flows.order import PurchaseContext
from swo_aws_extension.swo.cloud_orchestrator.client import CloudOrchestratorClient
from swo_aws_extension.swo.cloud_orchestrator.errors import (
    CloudOrchestratorError,
    CloudOrchestratorMissingExecutionArnError,
)

MODULE = "swo_aws_extension.flows.cloud_orchestrator_utils"
EXECUTION_PREFIX = "arn:aws:states:eu-west-1:822835360798:execution"
FIRST_EXECUTION_ARN = f"{EXECUTION_PREFIX}:deployment-1155d5f6:execution-54b05eea"
SECOND_EXECUTION_ARN = f"{EXECUTION_PREFIX}:deployment-bf570ae0:execution-789355e7"
EXECUTION_ARNS = (FIRST_EXECUTION_ARN, SECOND_EXECUTION_ARN)


@pytest.fixture
def upgrade_response():
    # Real Cloud Orchestrator upgrade response: one execution per deployment of the account.
    return {
        "executions": [
            {
                "execution_arn": FIRST_EXECUTION_ARN,
                "deployment_id": "f54e1c4b-3d90-4489-8ec6-f2b1157daf3b",
            },
            {
                "execution_arn": SECOND_EXECUTION_ARN,
                "deployment_id": "5fb1a5e9-2678-4cd1-92f0-830559483b4d",
            },
        ]
    }


def test_onboard(mocker, config):
    co_client_mock = mocker.MagicMock(spec=CloudOrchestratorClient)
    co_client_mock.onboard_customer.return_value = {
        "execution_arn": "arn:aws:states:us-east-1:123456789012:execution:test"
    }
    mocker.patch(f"{MODULE}.CloudOrchestratorClient", return_value=co_client_mock)

    result = onboard(config, {"payload": "data"}, "ORD-001")  # act

    assert result == "arn:aws:states:us-east-1:123456789012:execution:test"
    co_client_mock.onboard_customer.assert_called_once_with({"payload": "data"})


def test_onboard_missing_execution_arn(mocker, config, caplog):
    co_client_mock = mocker.MagicMock(spec=CloudOrchestratorClient)
    co_client_mock.onboard_customer.return_value = {}
    mocker.patch(f"{MODULE}.CloudOrchestratorClient", return_value=co_client_mock)

    result = onboard(config, {"payload": "data"}, "ORD-001")  # act

    assert not result
    assert "ORD-001 - Onboard response missing execution_arn" in caplog.text


def test_onboard_request_pls(order_factory, order_parameters_factory):
    order = order_factory(
        order_parameters=order_parameters_factory(
            mpa_id="123456789012",
            support_type=SupportTypesEnum.PARTNER_LED_SUPPORT.value,
        )
    )
    context = PurchaseContext.from_order_data(order)

    result = get_feature_version_onboard_request(context)

    assert result["customer"] == "A buyer"
    assert result["scu"] == DEFAULT_SCU
    assert result["pma"] == "123456789012"
    assert result["master_payer_id"] == "123456789012"
    assert result["support_type"] == SupportTypesEnum.PARTNER_LED_SUPPORT.value
    assert result["onboarding_type"] == CLOUD_ORCHESTRATOR_ONBOARDING_TYPE


def test_onboard_request_resold_support(order_factory, order_parameters_factory):
    order = order_factory(
        order_parameters=order_parameters_factory(
            mpa_id="123456789012",
            support_type=SupportTypesEnum.AWS_RESOLD_SUPPORT.value,
        )
    )
    context = PurchaseContext.from_order_data(order)

    result = get_feature_version_onboard_request(context)

    assert result["customer"] == "A buyer"
    assert result["scu"] == DEFAULT_SCU
    assert result["pma"] == "123456789012"
    assert result["master_payer_id"] == "123456789012"
    assert result["support_type"] == SupportTypesEnum.AWS_RESOLD_SUPPORT.value
    assert result["onboarding_type"] == CLOUD_ORCHESTRATOR_ONBOARDING_TYPE


def test_onboard_request_master_payer_id(order_factory, order_parameters_factory):
    order = order_factory(order_parameters=order_parameters_factory(mpa_id="123456789012"))
    context = PurchaseContext.from_order_data(order)

    result = get_feature_version_onboard_request(context)

    assert result["customer"] == "A buyer"
    assert result["scu"] == DEFAULT_SCU
    assert result["pma"] == "123456789012"
    assert result["master_payer_id"] == "123456789012"
    assert result["support_type"] == SupportTypesEnum.PARTNER_LED_SUPPORT.value
    assert result["onboarding_type"] == CLOUD_ORCHESTRATOR_ONBOARDING_TYPE


def test_onboard_request_customer_name(order_factory, order_parameters_factory, buyer_factory):
    buyer = buyer_factory(name="Acme Corp")
    order = order_factory(
        order_parameters=order_parameters_factory(mpa_id="123456789012"),
        buyer=buyer,
    )
    context = PurchaseContext.from_order_data(order)

    result = get_feature_version_onboard_request(context)

    assert result["customer"] == "Acme Corp"
    assert result["scu"] == DEFAULT_SCU
    assert result["pma"] == "123456789012"
    assert result["master_payer_id"] == "123456789012"
    assert result["support_type"] == SupportTypesEnum.PARTNER_LED_SUPPORT.value
    assert result["onboarding_type"] == CLOUD_ORCHESTRATOR_ONBOARDING_TYPE


def test_onboard_request_customer_scu(order_factory, order_parameters_factory):
    buyer = {
        "id": "BUY-1111-1111",
        "name": "A buyer",
        "externalIds": {"erpCustomer": "US-SCU-999999"},
    }
    order = order_factory(
        order_parameters=order_parameters_factory(mpa_id="123456789012"),
        buyer=buyer,
    )
    context = PurchaseContext.from_order_data(order)

    result = get_feature_version_onboard_request(context)

    assert result["customer"] == "A buyer"
    assert result["scu"] == "US-SCU-999999"
    assert result["pma"] == "123456789012"
    assert result["master_payer_id"] == "123456789012"
    assert result["support_type"] == SupportTypesEnum.PARTNER_LED_SUPPORT.value
    assert result["onboarding_type"] == CLOUD_ORCHESTRATOR_ONBOARDING_TYPE


def test_onboard_request_dummy_scu_fallback(order_factory, order_parameters_factory):
    order = order_factory(
        order_parameters=order_parameters_factory(mpa_id="123456789012"),
    )
    context = PurchaseContext.from_order_data(order)

    result = get_feature_version_onboard_request(context)

    assert result["customer"] == "A buyer"
    assert result["scu"] == DEFAULT_SCU
    assert result["pma"] == "123456789012"
    assert result["master_payer_id"] == "123456789012"
    assert result["support_type"] == SupportTypesEnum.PARTNER_LED_SUPPORT.value
    assert result["onboarding_type"] == CLOUD_ORCHESTRATOR_ONBOARDING_TYPE


def test_upgrade_returns_every_execution_arn(mocker, config, upgrade_response):
    co_client_mock = mocker.MagicMock(spec=CloudOrchestratorClient)
    co_client_mock.upgrade_customer.return_value = upgrade_response
    mocker.patch(f"{MODULE}.CloudOrchestratorClient", return_value=co_client_mock)

    result = upgrade(config, {"payload": "data"}, "ORD-001")  # act

    assert result == list(EXECUTION_ARNS)
    co_client_mock.upgrade_customer.assert_called_once_with({"payload": "data"})


def test_upgrade_skips_executions_without_arn(mocker, config):
    co_client_mock = mocker.MagicMock(spec=CloudOrchestratorClient)
    co_client_mock.upgrade_customer.return_value = {
        "executions": [
            {"deployment_id": "f54e1c4b-3d90-4489-8ec6-f2b1157daf3b"},
            {"execution_arn": "", "deployment_id": "0c1d7a6e-5b2f-4c3d-9e8f-7a6b5c4d3e2f"},
            {
                "execution_arn": SECOND_EXECUTION_ARN,
                "deployment_id": "5fb1a5e9-2678-4cd1-92f0-830559483b4d",
            },
        ]
    }
    mocker.patch(f"{MODULE}.CloudOrchestratorClient", return_value=co_client_mock)

    result = upgrade(config, {"payload": "data"}, "ORD-001")  # act

    assert result == [SECOND_EXECUTION_ARN]


@pytest.mark.parametrize(
    "upgrade_response",
    [
        {},
        {"executions": []},
        {"executions": None},
        {"executions": [{"deployment_id": "f54e1c4b-3d90-4489-8ec6-f2b1157daf3b"}]},
    ],
)
def test_upgrade_missing_execution_arns(mocker, config, upgrade_response):
    co_client_mock = mocker.MagicMock(spec=CloudOrchestratorClient)
    co_client_mock.upgrade_customer.return_value = upgrade_response
    mocker.patch(f"{MODULE}.CloudOrchestratorClient", return_value=co_client_mock)

    with pytest.raises(CloudOrchestratorMissingExecutionArnError) as error:
        upgrade(config, {"payload": "data"}, "ORD-001")

    assert error.value.upgrade_response == upgrade_response
    assert str(error.value) == "Upgrade response has no executions[].execution_arn to poll"


def test_onboard_status_succeeds_immediately(mocker, config, order_factory):
    order = order_factory()
    context = PurchaseContext.from_order_data(order)
    co_client_mock = mocker.MagicMock(spec=CloudOrchestratorClient)
    co_client_mock.get_deployment_status.return_value = {
        "status": DeploymentStatusEnum.SUCCEEDED.value
    }
    mocker.patch(f"{MODULE}.CloudOrchestratorClient", return_value=co_client_mock)

    result = check_onboard_status(config, context, "arn:test")

    assert result == DeploymentStatusEnum.SUCCEEDED.value
    co_client_mock.get_deployment_status.assert_called_once_with("arn:test")


def test_check_onboard_status_failed_immediately(mocker, config, order_factory):
    order = order_factory()
    context = PurchaseContext.from_order_data(order)
    co_client_mock = mocker.MagicMock(spec=CloudOrchestratorClient)
    co_client_mock.get_deployment_status.return_value = {
        "status": DeploymentStatusEnum.FAILED.value
    }
    mocker.patch(f"{MODULE}.CloudOrchestratorClient", return_value=co_client_mock)

    result = check_onboard_status(config, context, "arn:test")

    assert result == DeploymentStatusEnum.FAILED.value
    co_client_mock.get_deployment_status.assert_called_once_with("arn:test")


def test_check_onboard_status_running(mocker, config, order_factory):
    order = order_factory()
    context = PurchaseContext.from_order_data(order)
    co_client_mock = mocker.MagicMock(spec=CloudOrchestratorClient)
    co_client_mock.get_deployment_status.return_value = {
        "status": DeploymentStatusEnum.RUNNING.value
    }
    mocker.patch(f"{MODULE}.CloudOrchestratorClient", return_value=co_client_mock)

    result = check_onboard_status(config, context, "arn:test")

    assert result == DeploymentStatusEnum.RUNNING.value
    co_client_mock.get_deployment_status.assert_called_once_with("arn:test")


def test_check_onboard_status_empty_status(mocker, config, order_factory):
    order = order_factory()
    context = PurchaseContext.from_order_data(order)
    co_client_mock = mocker.MagicMock(spec=CloudOrchestratorClient)
    co_client_mock.get_deployment_status.return_value = {"status": ""}
    mocker.patch(f"{MODULE}.CloudOrchestratorClient", return_value=co_client_mock)

    result = check_onboard_status(config, context, "arn:test")

    assert not result
    co_client_mock.get_deployment_status.assert_called_once_with("arn:test")


def test_offboard_request_has_onboard_shape(order_factory):
    context = PurchaseContext.from_order_data(order_factory())

    result = get_offboard_request(context)

    assert result == get_feature_version_onboard_request(context)


@pytest.mark.parametrize(
    ("offboard_response", "expected"),
    [
        ({"execution_arn": FIRST_EXECUTION_ARN}, [FIRST_EXECUTION_ARN]),
        (
            {"executions": [{"execution_arn": FIRST_EXECUTION_ARN}, {"deployment_id": "d-1"}]},
            [FIRST_EXECUTION_ARN],
        ),
        ({"executions": "not a list"}, []),
        ({"executions": ["not an object"]}, []),
        ({}, []),
    ],
)
def test_offboard_returns_execution_arns(mocker, config, offboard_response, expected):
    co_client_mock = mocker.MagicMock(spec=CloudOrchestratorClient)
    co_client_mock.offboard_customer.return_value = offboard_response
    mocker.patch(f"{MODULE}.CloudOrchestratorClient", return_value=co_client_mock)

    result = offboard(config, {"payload": "data"})

    assert result == expected


@pytest.mark.parametrize("offboard_response", [["a list"], "text", None])
def test_offboard_rejects_non_object_response(mocker, config, offboard_response):
    co_client_mock = mocker.MagicMock(spec=CloudOrchestratorClient)
    co_client_mock.offboard_customer.return_value = offboard_response
    mocker.patch(f"{MODULE}.CloudOrchestratorClient", return_value=co_client_mock)

    with pytest.raises(CloudOrchestratorError):
        offboard(config, {"payload": "data"})
