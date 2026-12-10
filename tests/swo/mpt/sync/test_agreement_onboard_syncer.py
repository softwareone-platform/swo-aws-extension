import pytest
from freezegun import freeze_time
from mpt_extension_sdk.mpt_http.wrap_http_error import MPTError

from swo_aws_extension.constants import (
    CustomerRolesDeployed,
    DeploymentStatusEnum,
    FulfillmentParametersEnum,
    MigrationOrderEnum,
)
from swo_aws_extension.flows.cloud_orchestrator_utils import get_agreement_onboard_request
from swo_aws_extension.parameters import get_agreement_sync
from swo_aws_extension.swo.cloud_orchestrator.errors import CloudOrchestratorError
from swo_aws_extension.swo.mpt.sync.agreement_onboard_syncer import is_onboard_needed

ROLES_YES = CustomerRolesDeployed.YES
ROLES_NO = CustomerRolesDeployed.NO_DEPLOYED
MIGRATED = MigrationOrderEnum.YES.value
NOT_MIGRATED = MigrationOrderEnum.NO_MIGRATION.value
AGREEMENT_SYNC = FulfillmentParametersEnum.AGREEMENT_SYNC.value
NO_ONBOARDING_PARAMETERS = (
    pytest.param(
        [{"externalId": AGREEMENT_SYNC, "value": {"onboarding": None}}], id="null-onboarding"
    ),
    pytest.param([{"externalId": AGREEMENT_SYNC, "value": None}], id="null-agreement-sync"),
    pytest.param([], id="missing-agreement-sync"),
)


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


@pytest.mark.parametrize(
    ("onboard_status", "expected_result"),
    [
        (DeploymentStatusEnum.PENDING, False),
        (DeploymentStatusEnum.RUNNING, False),
        (DeploymentStatusEnum.SUCCEEDED, True),
        (DeploymentStatusEnum.FAILED, True),
    ],
)
def test_is_onboard_needed_by_onboard_status(
    roles_agreement_factory, onboard_status, expected_result
):
    agreement = roles_agreement_factory(onboard_status=onboard_status)

    result = is_onboard_needed(agreement, ROLES_NO, ROLES_YES)  # act

    assert result is expected_result


@freeze_time("2026-12-09T08:30:00Z")
def test_start_stores_onboarding_data(
    mocker,
    agreement_factory,
    fulfillment_parameters_factory,
    fulfillment_update_factory,
    mock_onboard,
    mock_onboard_update_agreement,
    execution_arn,
    mpt_client,
    onboard_syncer,
):
    other_sync_data = {"status": "done"}
    agreement = agreement_factory(
        fulfillment_parameters=fulfillment_parameters_factory(
            agreement_sync={
                "onboarding": {
                    "onboardingArn": "arn:previous",
                    "status": DeploymentStatusEnum.SUCCEEDED,
                    "startedAt": "2026-11-01T08:30:00+00:00",
                },
                "otherSync": other_sync_data,
            }
        )
    )
    expected_request = get_agreement_onboard_request(agreement)
    expected_sync_data = {
        "onboarding": {
            "onboardingArn": execution_arn,
            "status": DeploymentStatusEnum.PENDING,
            "startedAt": "2026-12-09T08:30:00+00:00",
        },
        "otherSync": other_sync_data,
    }
    mock_onboard.return_value = execution_arn

    result = onboard_syncer.start(agreement)  # act

    assert result is True
    mock_onboard.assert_called_once_with(mocker.ANY, expected_request, agreement["id"])
    mock_onboard_update_agreement.assert_called_once_with(
        mpt_client,
        agreement["id"],
        parameters=fulfillment_update_factory(
            FulfillmentParametersEnum.AGREEMENT_SYNC, expected_sync_data
        ),
    )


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


def test_start_store_error_reports_arn(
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
        "Store it in agreementSync.onboarding.onboardingArn, set "
        "agreementSync.onboarding.status to pending and customerRolesDeployed to yes "
        "before the next run"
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


@pytest.mark.parametrize(
    "onboard_status",
    ["", DeploymentStatusEnum.SUCCEEDED, DeploymentStatusEnum.FAILED],
)
def test_status_check_skipped_when_not_in_progress(
    roles_agreement_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    mock_onboard_send_exception,
    execution_arn,
    onboard_syncer,
    onboard_status,
):
    agreement = roles_agreement_factory(execution_arn=execution_arn, onboard_status=onboard_status)

    onboard_syncer.process(agreement)  # act

    mock_onboard_co_client.get_deployment_status.assert_not_called()
    mock_onboard_update_agreement.assert_not_called()
    mock_onboard_send_exception.assert_not_called()


@pytest.mark.parametrize("fulfillment_parameters", NO_ONBOARDING_PARAMETERS)
def test_status_check_skipped_without_onboarding_data(
    agreement_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    mock_onboard_send_exception,
    onboard_syncer,
    fulfillment_parameters,
):
    agreement = agreement_factory(fulfillment_parameters=fulfillment_parameters)

    onboard_syncer.process(agreement)  # act

    mock_onboard_co_client.get_deployment_status.assert_not_called()
    mock_onboard_update_agreement.assert_not_called()
    mock_onboard_send_exception.assert_not_called()


@pytest.mark.parametrize("fulfillment_parameters", NO_ONBOARDING_PARAMETERS)
def test_is_onboard_needed_without_onboarding_data(agreement_factory, fulfillment_parameters):
    agreement = agreement_factory(fulfillment_parameters=fulfillment_parameters)

    result = is_onboard_needed(agreement, ROLES_NO, ROLES_YES)  # act

    assert result is True


@pytest.mark.parametrize(
    ("previous_onboarding_status", "reported_status", "expected_status"),
    [
        (DeploymentStatusEnum.PENDING, "running", DeploymentStatusEnum.RUNNING),
        (DeploymentStatusEnum.RUNNING, "succeeded", DeploymentStatusEnum.SUCCEEDED),
        (DeploymentStatusEnum.RUNNING, "SUCCEEDED", DeploymentStatusEnum.SUCCEEDED),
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
    previous_onboarding_status,
    reported_status,
    expected_status,
):
    agreement = roles_agreement_factory(
        execution_arn=execution_arn, onboard_status=previous_onboarding_status
    )
    expected_sync_data = {"onboarding": {"onboardingArn": execution_arn, "status": expected_status}}
    mock_onboard_co_client.get_deployment_status.return_value = {"status": reported_status}

    onboard_syncer.process(agreement)  # act

    mock_onboard_co_client.get_deployment_status.assert_called_once_with(execution_arn)
    mock_onboard_update_agreement.assert_called_once_with(
        mpt_client,
        agreement["id"],
        parameters=fulfillment_update_factory(
            FulfillmentParametersEnum.AGREEMENT_SYNC, expected_sync_data
        ),
    )
    mock_onboard_send_exception.assert_not_called()


def test_status_check_keeps_other_sync_data(
    agreement_factory,
    fulfillment_parameters_factory,
    fulfillment_update_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    execution_arn,
    mpt_client,
    onboard_syncer,
):
    other_sync_data = {"status": "done"}
    started_at = "2026-12-01T08:30:00+00:00"
    agreement = agreement_factory(
        fulfillment_parameters=fulfillment_parameters_factory(
            agreement_sync={
                "onboarding": {
                    "onboardingArn": execution_arn,
                    "status": DeploymentStatusEnum.RUNNING,
                    "startedAt": started_at,
                },
                "otherSync": other_sync_data,
            }
        )
    )
    expected_sync_data = {
        "onboarding": {
            "onboardingArn": execution_arn,
            "status": DeploymentStatusEnum.SUCCEEDED,
            "startedAt": started_at,
        },
        "otherSync": other_sync_data,
    }
    mock_onboard_co_client.get_deployment_status.return_value = {
        "status": DeploymentStatusEnum.SUCCEEDED
    }

    onboard_syncer.process(agreement)  # act

    mock_onboard_update_agreement.assert_called_once_with(
        mpt_client,
        agreement["id"],
        parameters=fulfillment_update_factory(
            FulfillmentParametersEnum.AGREEMENT_SYNC, expected_sync_data
        ),
    )


def test_status_check_updates_agreement_in_memory(
    roles_agreement_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    execution_arn,
    onboard_syncer,
):
    agreement = roles_agreement_factory(
        execution_arn=execution_arn, onboard_status=DeploymentStatusEnum.RUNNING
    )
    expected_result = DeploymentStatusEnum.SUCCEEDED
    mock_onboard_co_client.get_deployment_status.return_value = {"status": expected_result}

    onboard_syncer.process(agreement)  # act

    assert get_agreement_sync(agreement)["onboarding"]["status"] == expected_result


def test_status_check_store_error_keeps_agreement_status(
    roles_agreement_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    mock_onboard_send_exception,
    execution_arn,
    onboard_syncer,
):
    expected_result = DeploymentStatusEnum.RUNNING
    agreement = roles_agreement_factory(execution_arn=execution_arn, onboard_status=expected_result)
    mock_onboard_co_client.get_deployment_status.return_value = {
        "status": DeploymentStatusEnum.FAILED
    }
    mock_onboard_update_agreement.side_effect = MPTError("update failed")

    onboard_syncer.process(agreement)  # act

    assert get_agreement_sync(agreement)["onboarding"]["status"] == expected_result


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
    expected_result = DeploymentStatusEnum.RUNNING
    mock_onboard_co_client.get_deployment_status.return_value = {"status": expected_result}

    onboard_syncer_dry_run.process(agreement)  # act

    mock_onboard_co_client.get_deployment_status.assert_called_once_with(execution_arn)
    mock_onboard_update_agreement.assert_not_called()
    assert get_agreement_sync(agreement)["onboarding"]["status"] == expected_result


def test_status_check_unchanged_status_skips_update(
    roles_agreement_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    execution_arn,
    onboard_syncer,
):
    previous_onboarding_status = DeploymentStatusEnum.RUNNING
    agreement = roles_agreement_factory(
        execution_arn=execution_arn, onboard_status=previous_onboarding_status
    )
    mock_onboard_co_client.get_deployment_status.return_value = {
        "status": previous_onboarding_status
    }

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
    expected_sync_data = {
        "onboarding": {"onboardingArn": execution_arn, "status": DeploymentStatusEnum.FAILED}
    }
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
            FulfillmentParametersEnum.AGREEMENT_SYNC, expected_sync_data
        ),
    )


def test_status_check_failed_store_error_skips_failed_alert(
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
        execution_arn=execution_arn, onboard_status=DeploymentStatusEnum.RUNNING
    )
    expected_message = (
        f"Failed to store status 'failed' of services onboarding {execution_arn} in agreementSync"
    )
    mock_onboard_co_client.get_deployment_status.return_value = {
        "status": DeploymentStatusEnum.FAILED
    }
    mock_onboard_update_agreement.side_effect = MPTError("update failed")

    onboard_syncer.process(agreement)  # act

    mock_onboard_send_exception.assert_called_once_with(
        mocker.ANY, onboard_notification_title, expected_message
    )


def test_status_check_failed_dry_run_skips_failed_alert(
    roles_agreement_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    mock_onboard_send_exception,
    execution_arn,
    onboard_syncer_dry_run,
):
    agreement = roles_agreement_factory(
        execution_arn=execution_arn, onboard_status=DeploymentStatusEnum.RUNNING
    )
    mock_onboard_co_client.get_deployment_status.return_value = {
        "status": DeploymentStatusEnum.FAILED
    }

    onboard_syncer_dry_run.process(agreement)  # act

    mock_onboard_update_agreement.assert_not_called()
    mock_onboard_send_exception.assert_not_called()


def test_status_check_missing_arn_notifies(
    mocker,
    roles_agreement_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    mock_onboard_send_exception,
    onboard_notification_title,
    onboard_syncer,
):
    agreement = roles_agreement_factory(onboard_status=DeploymentStatusEnum.PENDING)
    expected_message = (
        "Services onboarding status is pending but no execution ARN is stored. "
        "Store it in agreementSync.onboarding.onboardingArn"
    )

    onboard_syncer.process(agreement)  # act

    mock_onboard_co_client.get_deployment_status.assert_not_called()
    mock_onboard_update_agreement.assert_not_called()
    mock_onboard_send_exception.assert_called_once_with(
        mocker.ANY, onboard_notification_title, expected_message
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


@pytest.mark.parametrize(
    ("unexpected_status", "expected_status_text"),
    [("cancelled", "cancelled"), (None, "")],
)
def test_status_check_unexpected_status_notifies_and_skips_update(
    mocker,
    roles_agreement_factory,
    mock_onboard_co_client,
    mock_onboard_update_agreement,
    mock_onboard_send_exception,
    execution_arn,
    onboard_notification_title,
    onboard_syncer,
    unexpected_status,
    expected_status_text,
):
    agreement = roles_agreement_factory(
        execution_arn=execution_arn, onboard_status=DeploymentStatusEnum.PENDING
    )
    expected_message = (
        f"Unexpected services onboarding status '{expected_status_text}' for {execution_arn}"
    )
    mock_onboard_co_client.get_deployment_status.return_value = {"status": unexpected_status}

    onboard_syncer.process(agreement)  # act

    mock_onboard_update_agreement.assert_not_called()
    mock_onboard_send_exception.assert_called_once_with(
        mocker.ANY, onboard_notification_title, expected_message
    )
