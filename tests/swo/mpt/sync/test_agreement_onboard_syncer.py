import pytest
from mpt_api_client.exceptions import MPTError

from swo_aws_extension.constants import (
    CustomerRolesDeployed,
    DeploymentStatusEnum,
    FulfillmentParametersEnum,
    MigrationOrderEnum,
)
from swo_aws_extension.flows.cloud_orchestrator_utils import get_agreement_onboard_request
from swo_aws_extension.swo.cloud_orchestrator.errors import CloudOrchestratorError
from swo_aws_extension.swo.mpt.sync.agreement_onboard_syncer import is_onboard_needed

ROLES_YES = CustomerRolesDeployed.YES
ROLES_NO = CustomerRolesDeployed.NO_DEPLOYED
MIGRATED = MigrationOrderEnum.YES.value
NOT_MIGRATED = MigrationOrderEnum.NO_MIGRATION.value


@pytest.mark.parametrize(
    ("stored_roles_deployed", "roles_deployed", "migration", "ticket_id", "expected_result"),
    [
        pytest.param(ROLES_NO, ROLES_YES, NOT_MIGRATED, "", True, id="roles-deployed-again"),
        pytest.param(ROLES_NO, ROLES_YES, MIGRATED, "", False, id="migrated-without-ticket"),
        pytest.param(ROLES_NO, ROLES_YES, MIGRATED, "CS0001", True, id="migrated-with-ticket"),
        pytest.param(ROLES_YES, ROLES_YES, NOT_MIGRATED, "", False, id="roles-still-deployed"),
        pytest.param(None, ROLES_YES, NOT_MIGRATED, "", False, id="roles-never-stored"),
        pytest.param(ROLES_NO, ROLES_NO, NOT_MIGRATED, "", False, id="roles-still-missing"),
    ],
)
def test_is_onboard_needed(
    roles_agreement_factory,
    stored_roles_deployed,
    roles_deployed,
    migration,
    ticket_id,
    expected_result,
):
    agreement = roles_agreement_factory(migration=migration, ticket_id=ticket_id)

    result = is_onboard_needed(agreement, stored_roles_deployed, roles_deployed)  # act

    assert result is expected_result


def test_start_stores_execution_arn_and_pending_status(
    mocker,
    roles_agreement_factory,
    fulfillment_update_factory,
    mock_onboard,
    mock_onboard_update_agreement,
    execution_arn,
    mpt_client,
    onboard_syncer,
):
    agreement = roles_agreement_factory()
    expected_request = get_agreement_onboard_request(agreement)
    mock_onboard.return_value = execution_arn

    result = onboard_syncer.start(agreement)  # act

    assert result is True
    mock_onboard.assert_called_once_with(mocker.ANY, expected_request, agreement["id"])
    assert mock_onboard_update_agreement.call_args_list == [
        mocker.call(
            mpt_client,
            agreement["id"],
            parameters=fulfillment_update_factory(
                FulfillmentParametersEnum.EXECUTION_ARN, execution_arn
            ),
        ),
        mocker.call(
            mpt_client,
            agreement["id"],
            parameters=fulfillment_update_factory(
                FulfillmentParametersEnum.ROLES_SYNC_ONBOARD_STATUS, DeploymentStatusEnum.PENDING
            ),
        ),
    ]


def test_start_onboard_error_notifies_and_stops(
    mocker,
    roles_agreement_factory,
    mock_onboard,
    mock_onboard_update_agreement,
    mock_onboard_send_exception,
    onboard_notification_title,
    onboard_syncer,
):
    agreement = roles_agreement_factory()
    expected_message = "Failed to start the services onboarding"
    mock_onboard.side_effect = CloudOrchestratorError("onboard failed")

    result = onboard_syncer.start(agreement)  # act

    assert result is False
    mock_onboard_send_exception.assert_called_once_with(
        mocker.ANY, onboard_notification_title, expected_message
    )
    mock_onboard_update_agreement.assert_not_called()


def test_start_without_execution_arn_notifies_and_stops(
    mocker,
    roles_agreement_factory,
    mock_onboard,
    mock_onboard_update_agreement,
    mock_onboard_send_exception,
    onboard_notification_title,
    onboard_syncer,
):
    agreement = roles_agreement_factory()
    expected_message = "Services onboarding returned no execution ARN"
    mock_onboard.return_value = ""

    result = onboard_syncer.start(agreement)  # act

    assert result is False
    mock_onboard_send_exception.assert_called_once_with(
        mocker.ANY, onboard_notification_title, expected_message
    )
    mock_onboard_update_agreement.assert_not_called()


def test_start_execution_arn_store_error_reports_arn(
    mocker,
    roles_agreement_factory,
    mock_onboard,
    mock_onboard_update_agreement,
    mock_onboard_send_exception,
    execution_arn,
    onboard_notification_title,
    onboard_syncer,
):
    agreement = roles_agreement_factory()
    expected_message = (
        f"Services onboarding {execution_arn} was started but could not be stored. "
        "Store it in executionArn and set rolesSyncOnboardStatus to pending before the next run"
    )
    mock_onboard.return_value = execution_arn
    mock_onboard_update_agreement.side_effect = MPTError("update failed")

    result = onboard_syncer.start(agreement)  # act

    assert result is True
    mock_onboard_send_exception.assert_called_once_with(
        mocker.ANY, onboard_notification_title, expected_message
    )
    mock_onboard_update_agreement.assert_called_once()


def test_start_dry_run_skips_onboard_and_writes(
    roles_agreement_factory,
    mock_onboard,
    mock_onboard_update_agreement,
    onboard_syncer_dry_run,
):
    agreement = roles_agreement_factory()

    result = onboard_syncer_dry_run.start(agreement)  # act

    assert result is True
    mock_onboard.assert_not_called()
    mock_onboard_update_agreement.assert_not_called()


def test_status_check_skipped_without_onboard_status(
    roles_agreement_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    onboard_syncer,
):
    agreement = roles_agreement_factory()

    onboard_syncer.process(agreement)  # act

    mock_onboard_co_client.get_deployment_status.assert_not_called()
    mock_onboard_update_agreement.assert_not_called()


@pytest.mark.parametrize(
    ("stored_status", "new_status"),
    [
        (DeploymentStatusEnum.PENDING, DeploymentStatusEnum.RUNNING),
        (DeploymentStatusEnum.RUNNING, DeploymentStatusEnum.SUCCEEDED),
    ],
)
def test_status_check_stores_changed_status(
    roles_agreement_factory,
    fulfillment_update_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    mock_onboard_send_exception,
    execution_arn,
    mpt_client,
    onboard_syncer,
    stored_status,
    new_status,
):
    agreement = roles_agreement_factory(execution_arn=execution_arn, onboard_status=stored_status)
    mock_onboard_co_client.get_deployment_status.return_value = {"status": new_status}

    onboard_syncer.process(agreement)  # act

    mock_onboard_co_client.get_deployment_status.assert_called_once_with(execution_arn)
    mock_onboard_update_agreement.assert_called_once_with(
        mpt_client,
        agreement["id"],
        parameters=fulfillment_update_factory(
            FulfillmentParametersEnum.ROLES_SYNC_ONBOARD_STATUS, new_status
        ),
    )
    mock_onboard_send_exception.assert_not_called()


def test_status_check_dry_run_skips_update(
    roles_agreement_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    execution_arn,
    onboard_syncer_dry_run,
):
    agreement = roles_agreement_factory(
        execution_arn=execution_arn, onboard_status=DeploymentStatusEnum.PENDING
    )
    mock_onboard_co_client.get_deployment_status.return_value = {
        "status": DeploymentStatusEnum.RUNNING
    }

    onboard_syncer_dry_run.process(agreement)  # act

    mock_onboard_co_client.get_deployment_status.assert_called_once_with(execution_arn)
    mock_onboard_update_agreement.assert_not_called()


def test_status_check_unchanged_status_skips_update(
    roles_agreement_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    execution_arn,
    onboard_syncer,
):
    stored_status = DeploymentStatusEnum.RUNNING
    agreement = roles_agreement_factory(execution_arn=execution_arn, onboard_status=stored_status)
    mock_onboard_co_client.get_deployment_status.return_value = {"status": stored_status}

    onboard_syncer.process(agreement)  # act

    mock_onboard_update_agreement.assert_not_called()


def test_status_check_failed_notifies_and_stores_status(
    mocker,
    roles_agreement_factory,
    fulfillment_update_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    mock_onboard_send_exception,
    execution_arn,
    onboard_notification_title,
    mpt_client,
    onboard_syncer,
):
    agreement = roles_agreement_factory(
        execution_arn=execution_arn, onboard_status=DeploymentStatusEnum.RUNNING
    )
    expected_message = f"Services onboarding {execution_arn} failed in Cloud Orchestrator"
    mock_onboard_co_client.get_deployment_status.return_value = {
        "status": DeploymentStatusEnum.FAILED
    }

    onboard_syncer.process(agreement)  # act

    mock_onboard_send_exception.assert_called_once_with(
        mocker.ANY, onboard_notification_title, expected_message
    )
    mock_onboard_update_agreement.assert_called_once_with(
        mpt_client,
        agreement["id"],
        parameters=fulfillment_update_factory(
            FulfillmentParametersEnum.ROLES_SYNC_ONBOARD_STATUS, DeploymentStatusEnum.FAILED
        ),
    )


def test_status_check_error_notifies_and_keeps_status(
    mocker,
    roles_agreement_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    mock_onboard_send_exception,
    execution_arn,
    onboard_notification_title,
    onboard_syncer,
):
    agreement = roles_agreement_factory(
        execution_arn=execution_arn, onboard_status=DeploymentStatusEnum.PENDING
    )
    expected_message = f"Failed to check the services onboarding {execution_arn}"
    mock_onboard_co_client.get_deployment_status.side_effect = CloudOrchestratorError(
        "status failed"
    )

    onboard_syncer.process(agreement)  # act

    mock_onboard_send_exception.assert_called_once_with(
        mocker.ANY, onboard_notification_title, expected_message
    )
    mock_onboard_update_agreement.assert_not_called()


def test_status_check_unexpected_status_skips_update(
    roles_agreement_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    mock_onboard_send_exception,
    execution_arn,
    onboard_syncer,
):
    unexpected_status = "cancelled"
    agreement = roles_agreement_factory(
        execution_arn=execution_arn, onboard_status=DeploymentStatusEnum.PENDING
    )
    mock_onboard_co_client.get_deployment_status.return_value = {"status": unexpected_status}

    onboard_syncer.process(agreement)  # act

    mock_onboard_update_agreement.assert_not_called()
    mock_onboard_send_exception.assert_not_called()
