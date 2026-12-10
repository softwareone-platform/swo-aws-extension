import pytest


@pytest.fixture
def roles_summary_values():
    return {
        "customer_name": "Customer name",
        "agreement_id": "AGR-0000-0000-0000",
        "buyer_external_id": "US-SCU-000000",
        "seller_country": "US",
        "master_payer_id": "123456789012",
        "support_type": "PartnerLedSupport",
        "technical_contact_name": "Jane Roe",
        "technical_contact_email": "jane.roe@example.com",
        "technical_contact_phone": "+34600111222",
    }
