from mpt_extension_sdk.mpt_http.wrap_http_error import MPTError

from swo_aws_extension.constants import (
    CustomerRolesDeployed,
    FulfillmentParametersEnum,
    MigrationOrderEnum,
    SupportTypesEnum,
)
from swo_aws_extension.swo.cloud_orchestrator.errors import CloudOrchestratorError
from swo_aws_extension.swo.crm_service.errors import CRMError
from swo_aws_extension.swo.mpt.sync.agreement_roles_syncer import AgreementRolesSyncer
from swo_aws_extension.swo.notifications.templates.roles_not_deployed import (
    ROLES_NOT_DEPLOYED_TEMPLATE,
)


def test_roles_check_uses_vendor_master_payer_id(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_update_agreement,
    roles_syncer,
):
    expected_master_payer_id = "123456789012"
    agreement = roles_agreement_factory(mpa_id=expected_master_payer_id)
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": True}

    roles_syncer.process(agreement)  # act

    mock_cloud_orchestrator_client.get_bootstrap_role_status.assert_called_once_with(
        expected_master_payer_id
    )


def test_roles_removed_resold_creates_ticket_without_email(
    roles_agreement_factory,
    fulfillment_update_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    mock_roles_email_manager,
    mpt_client,
    roles_syncer,
):
    agreement = roles_agreement_factory()
    expected_ticket_id = "CS0001"
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": False}
    mock_roles_crm_client.create_service_request.return_value = {"id": expected_ticket_id}

    roles_syncer.process(agreement)  # act

    mock_roles_update_agreement.assert_any_call(
        mpt_client,
        agreement["id"],
        parameters=fulfillment_update_factory(
            FulfillmentParametersEnum.CUSTOMER_ROLES_DEPLOYED,
            CustomerRolesDeployed.NO_DEPLOYED,
        ),
    )
    mock_roles_update_agreement.assert_any_call(
        mpt_client,
        agreement["id"],
        parameters=fulfillment_update_factory(
            FulfillmentParametersEnum.CRM_ROLES_SYNC_TICKET_ID, expected_ticket_id
        ),
    )
    mock_roles_email_manager.send_email.assert_not_called()


def test_roles_removed_ples_creates_ticket_and_sends_email(
    roles_agreement_factory,
    fulfillment_update_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    mock_roles_email_manager,
    mpt_client,
    roles_syncer,
):
    agreement = roles_agreement_factory(support_type=SupportTypesEnum.PARTNER_LED_SUPPORT.value)
    expected_ticket_id = "CS0002"
    expected_recipients = ["john.doe@example.com"]
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": False}
    mock_roles_crm_client.create_service_request.return_value = {"id": expected_ticket_id}

    roles_syncer.process(agreement)  # act

    mock_roles_update_agreement.assert_any_call(
        mpt_client,
        agreement["id"],
        parameters=fulfillment_update_factory(
            FulfillmentParametersEnum.CRM_ROLES_SYNC_TICKET_ID, expected_ticket_id
        ),
    )
    mock_roles_email_manager.send_email.assert_called_once()
    recipients, subject, _ = mock_roles_email_manager.send_email.call_args.args
    assert recipients == expected_recipients
    assert subject == ROLES_NOT_DEPLOYED_TEMPLATE.subject


def test_ples_never_deployed_without_ticket_creates_ticket_and_sends_email(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    mock_roles_email_manager,
    roles_syncer,
):
    agreement = roles_agreement_factory(
        roles_deployed=CustomerRolesDeployed.NO_DEPLOYED.value,
        support_type=SupportTypesEnum.PARTNER_LED_SUPPORT.value,
    )
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": False}
    mock_roles_crm_client.create_service_request.return_value = {"id": "CS0003"}

    roles_syncer.process(agreement)  # act

    mock_roles_crm_client.create_service_request.assert_called_once()
    mock_roles_email_manager.send_email.assert_called_once()


def test_ples_never_deployed_with_order_ticket_creates_ticket_and_sends_email(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    mock_roles_email_manager,
    roles_syncer,
):
    order_ticket_id = "CS0100"
    agreement = roles_agreement_factory(
        roles_deployed=CustomerRolesDeployed.NO_DEPLOYED.value,
        order_ticket_id=order_ticket_id,
        support_type=SupportTypesEnum.PARTNER_LED_SUPPORT.value,
    )
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": False}
    mock_roles_crm_client.create_service_request.return_value = {"id": "CS0101"}

    roles_syncer.process(agreement)  # act

    mock_roles_crm_client.create_service_request.assert_called_once()
    mock_roles_email_manager.send_email.assert_called_once()


def test_ples_never_deployed_with_stored_ticket_does_nothing(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    mock_roles_email_manager,
    roles_syncer,
):
    agreement = roles_agreement_factory(
        roles_deployed=CustomerRolesDeployed.NO_DEPLOYED.value,
        ticket_id="CS0004",
        support_type=SupportTypesEnum.PARTNER_LED_SUPPORT.value,
    )
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": False}

    roles_syncer.process(agreement)  # act

    mock_roles_crm_client.get_service_request.assert_not_called()
    mock_roles_crm_client.create_service_request.assert_not_called()
    mock_roles_update_agreement.assert_not_called()
    mock_roles_email_manager.send_email.assert_not_called()


def test_roles_removed_with_open_ticket_does_not_create_ticket(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    roles_syncer,
):
    stored_ticket_id = "CS0005"
    agreement = roles_agreement_factory(ticket_id=stored_ticket_id)
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": False}
    mock_roles_crm_client.get_service_request.return_value = {"state": "New"}

    roles_syncer.process(agreement)  # act

    mock_roles_crm_client.get_service_request.assert_called_once_with(
        agreement["id"], stored_ticket_id
    )
    mock_roles_crm_client.create_service_request.assert_not_called()


def test_roles_removed_with_resolved_ticket_creates_new_ticket(
    roles_agreement_factory,
    fulfillment_update_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    mpt_client,
    roles_syncer,
):
    agreement = roles_agreement_factory(ticket_id="CS0006")
    expected_ticket_id = "CS0007"
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": False}
    mock_roles_crm_client.get_service_request.return_value = {"state": "Resolved"}
    mock_roles_crm_client.create_service_request.return_value = {"id": expected_ticket_id}

    roles_syncer.process(agreement)  # act

    mock_roles_update_agreement.assert_any_call(
        mpt_client,
        agreement["id"],
        parameters=fulfillment_update_factory(
            FulfillmentParametersEnum.CRM_ROLES_SYNC_TICKET_ID, expected_ticket_id
        ),
    )


def test_roles_deployed_again_starts_onboarding(
    roles_agreement_factory,
    fulfillment_update_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    mock_roles_onboard_syncer,
    mpt_client,
    roles_syncer,
):
    agreement = roles_agreement_factory(roles_deployed=CustomerRolesDeployed.NO_DEPLOYED.value)
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": True}

    roles_syncer.process(agreement)  # act

    mock_roles_onboard_syncer.start.assert_called_once_with(agreement)
    mock_roles_update_agreement.assert_called_once_with(
        mpt_client,
        agreement["id"],
        parameters=fulfillment_update_factory(
            FulfillmentParametersEnum.CUSTOMER_ROLES_DEPLOYED, CustomerRolesDeployed.YES
        ),
    )
    mock_roles_crm_client.create_service_request.assert_not_called()


def test_roles_syncer_passes_dry_run_to_onboard_syncer(mock_roles_onboard_syncer_class, mpt_client):
    AgreementRolesSyncer(mpt_client, dry_run=True)  # act

    mock_roles_onboard_syncer_class.assert_called_once_with(mpt_client, dry_run=True)


def test_roles_deployed_again_starts_onboarding_before_saving_roles(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_update_agreement,
    mock_roles_onboard_syncer,
    roles_syncer,
):
    call_order = []
    expected_order = ["onboard", "roles"]
    agreement = roles_agreement_factory(roles_deployed=CustomerRolesDeployed.NO_DEPLOYED.value)
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": True}
    mock_roles_onboard_syncer.start.side_effect = lambda _: call_order.append("onboard") or True
    mock_roles_update_agreement.side_effect = lambda *args, **kwargs: call_order.append("roles")

    roles_syncer.process(agreement)  # act

    assert call_order == expected_order


def test_migrated_roles_deployed_again_without_ticket_skips_onboarding(
    roles_agreement_factory,
    fulfillment_update_factory,
    mock_cloud_orchestrator_client,
    mock_roles_update_agreement,
    mock_roles_onboard_syncer,
    mpt_client,
    roles_syncer,
):
    agreement = roles_agreement_factory(
        roles_deployed=CustomerRolesDeployed.NO_DEPLOYED.value,
        migration=MigrationOrderEnum.YES.value,
    )
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": True}

    roles_syncer.process(agreement)  # act

    mock_roles_onboard_syncer.start.assert_not_called()
    mock_roles_update_agreement.assert_called_once_with(
        mpt_client,
        agreement["id"],
        parameters=fulfillment_update_factory(
            FulfillmentParametersEnum.CUSTOMER_ROLES_DEPLOYED, CustomerRolesDeployed.YES
        ),
    )


def test_onboard_start_error_keeps_stored_roles_deployed(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_update_agreement,
    mock_roles_onboard_syncer,
    roles_syncer,
):
    agreement = roles_agreement_factory(roles_deployed=CustomerRolesDeployed.NO_DEPLOYED.value)
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": True}
    mock_roles_onboard_syncer.start.return_value = False

    roles_syncer.process(agreement)  # act

    mock_roles_update_agreement.assert_not_called()


def test_roles_still_deployed_does_nothing(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    roles_syncer,
):
    agreement = roles_agreement_factory()
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": True}

    roles_syncer.process(agreement)  # act

    mock_roles_update_agreement.assert_not_called()
    mock_roles_crm_client.create_service_request.assert_not_called()


def test_resold_never_deployed_does_nothing(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    roles_syncer,
):
    agreement = roles_agreement_factory(roles_deployed=CustomerRolesDeployed.NO_DEPLOYED.value)
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": False}

    roles_syncer.process(agreement)  # act

    mock_roles_update_agreement.assert_not_called()
    mock_roles_crm_client.create_service_request.assert_not_called()


def test_roles_check_error_notifies_and_stops(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_update_agreement,
    mock_roles_send_exception,
    roles_syncer,
):
    agreement = roles_agreement_factory()
    mock_cloud_orchestrator_client.get_bootstrap_role_status.side_effect = CloudOrchestratorError(
        "error"
    )

    roles_syncer.process(agreement)  # act

    mock_roles_send_exception.assert_called_once()
    mock_roles_update_agreement.assert_not_called()


def test_dry_run_skips_writes(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    mock_roles_email_manager,
    roles_syncer_dry_run,
):
    agreement = roles_agreement_factory(support_type=SupportTypesEnum.PARTNER_LED_SUPPORT.value)
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": False}

    roles_syncer_dry_run.process(agreement)  # act

    mock_roles_update_agreement.assert_not_called()
    mock_roles_crm_client.create_service_request.assert_not_called()
    mock_roles_email_manager.send_email.assert_not_called()


def test_ples_without_contact_email_skips_email(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    mock_roles_email_manager,
    roles_syncer,
):
    agreement = roles_agreement_factory(
        support_type=SupportTypesEnum.PARTNER_LED_SUPPORT.value, contact={}
    )
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": False}
    mock_roles_crm_client.create_service_request.return_value = {"id": "CS0008"}

    roles_syncer.process(agreement)  # act

    mock_roles_crm_client.create_service_request.assert_called_once()
    mock_roles_email_manager.send_email.assert_not_called()


def test_ticket_creation_error_keeps_stored_roles_deployed(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    mock_roles_email_manager,
    mock_roles_send_exception,
    roles_syncer,
):
    agreement = roles_agreement_factory(support_type=SupportTypesEnum.PARTNER_LED_SUPPORT.value)
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": False}
    mock_roles_crm_client.create_service_request.side_effect = CRMError("error")

    roles_syncer.process(agreement)  # act

    mock_roles_send_exception.assert_called_once()
    mock_roles_update_agreement.assert_not_called()
    mock_roles_email_manager.send_email.assert_not_called()


def test_ticket_id_store_error_skips_email_and_reports_ticket(
    roles_agreement_factory,
    fulfillment_update_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    mock_roles_email_manager,
    mock_roles_send_exception,
    mpt_client,
    roles_syncer,
):
    agreement = roles_agreement_factory(support_type=SupportTypesEnum.PARTNER_LED_SUPPORT.value)
    expected_ticket_id = "CS0012"
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": False}
    mock_roles_crm_client.create_service_request.return_value = {"id": expected_ticket_id}
    mock_roles_update_agreement.side_effect = [MPTError("update failed"), None]

    roles_syncer.process(agreement)  # act

    mock_roles_email_manager.send_email.assert_not_called()
    mock_roles_send_exception.assert_called_once()
    _, _, message = mock_roles_send_exception.call_args.args
    assert expected_ticket_id in message
    mock_roles_update_agreement.assert_called_with(
        mpt_client,
        agreement["id"],
        parameters=fulfillment_update_factory(
            FulfillmentParametersEnum.CUSTOMER_ROLES_DEPLOYED,
            CustomerRolesDeployed.NO_DEPLOYED,
        ),
    )


def test_ticket_read_error_does_not_create_ticket_or_update(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    mock_roles_send_exception,
    roles_syncer,
):
    agreement = roles_agreement_factory(ticket_id="CS0009")
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": False}
    mock_roles_crm_client.get_service_request.side_effect = CRMError("error")

    roles_syncer.process(agreement)  # act

    mock_roles_crm_client.create_service_request.assert_not_called()
    mock_roles_update_agreement.assert_not_called()
    mock_roles_send_exception.assert_not_called()


def test_parameter_update_error_notifies(
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_update_agreement,
    mock_roles_send_exception,
    roles_syncer,
):
    agreement = roles_agreement_factory(roles_deployed=CustomerRolesDeployed.NO_DEPLOYED.value)
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": True}
    mock_roles_update_agreement.side_effect = MPTError("update failed")

    roles_syncer.process(agreement)  # act

    mock_roles_send_exception.assert_called_once()


def test_ples_email_not_sent_does_not_log_sent(
    caplog,
    roles_agreement_factory,
    mock_cloud_orchestrator_client,
    mock_roles_crm_client,
    mock_roles_update_agreement,
    mock_roles_email_manager,
    roles_syncer,
):
    agreement = roles_agreement_factory(support_type=SupportTypesEnum.PARTNER_LED_SUPPORT.value)
    sent_message = "Customer roles email sent"
    mock_cloud_orchestrator_client.get_bootstrap_role_status.return_value = {"deployed": False}
    mock_roles_crm_client.create_service_request.return_value = {"id": "CS0011"}
    mock_roles_email_manager.send_email.return_value = False

    with caplog.at_level("INFO"):
        roles_syncer.process(agreement)  # act

    mock_roles_email_manager.send_email.assert_called_once()
    assert sent_message not in caplog.text
