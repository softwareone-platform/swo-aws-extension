from swo_aws_extension.constants import SupportTypesEnum
from swo_aws_extension.flows.steps.crm_tickets.templates.roles_removed import (
    ROLES_REMOVED_PLES_PARAGRAPH,
    ROLES_REMOVED_TEMPLATE,
)
from swo_aws_extension.swo.mpt.sync.roles_removed_ticket import (
    build_email_body,
    build_ticket_request,
    create_ticket,
)


def test_build_ticket_request_ples(roles_agreement_factory):
    master_payer_id = "123456789012"
    contact = {"firstName": "Jane", "lastName": "Roe", "email": "jane.roe@example.com"}
    agreement = roles_agreement_factory(
        support_type=SupportTypesEnum.PARTNER_LED_SUPPORT.value,
        contact=contact,
        mpa_id=master_payer_id,
    )
    expected_scu = "US-SCU-111111"
    expected_country = "US"
    expected_details = [
        agreement["id"],
        expected_scu,
        f"<b>Country:</b> {expected_country}",
        master_payer_id,
        "Jane Roe",
        contact["email"],
    ]

    result = build_ticket_request(agreement)

    assert result.title == ROLES_REMOVED_TEMPLATE.title
    assert result.additional_info == ROLES_REMOVED_TEMPLATE.additional_info
    assert ROLES_REMOVED_PLES_PARAGRAPH in result.summary
    assert all(detail in result.summary for detail in expected_details)


def test_build_ticket_request_resold(roles_agreement_factory):
    agreement = roles_agreement_factory(support_type=SupportTypesEnum.AWS_RESOLD_SUPPORT.value)

    result = build_ticket_request(agreement)

    assert ROLES_REMOVED_PLES_PARAGRAPH not in result.summary


def test_create_ticket_returns_ticket_id(roles_agreement_factory, mock_roles_crm_client):
    agreement = roles_agreement_factory()
    expected_ticket_id = "CS0010"
    mock_roles_crm_client.create_service_request.return_value = {"id": expected_ticket_id}

    result = create_ticket(agreement)

    assert result == expected_ticket_id
    mock_roles_crm_client.create_service_request.assert_called_once_with(
        agreement["id"], build_ticket_request(agreement)
    )


def test_build_email_body(roles_agreement_factory):
    master_payer_id = "123456789012"
    contact = {"firstName": "Jane", "lastName": "Roe", "email": "jane.roe@example.com"}
    agreement = roles_agreement_factory(contact=contact, mpa_id=master_payer_id)
    expected_details = ["Dear Jane Roe,", f"AWS account: {master_payer_id}"]

    result = build_email_body(agreement)

    assert all(detail in result for detail in expected_details)
