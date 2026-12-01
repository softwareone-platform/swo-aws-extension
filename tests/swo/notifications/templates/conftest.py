import pytest


@pytest.fixture
def roles_not_deployed_values():
    return {
        "technical_contact_name": "Jane Roe",
        "master_payer_id": "123456789012",
    }
