import pytest

from swo_aws_extension.constants import SubscriptionStatus
from swo_aws_extension.swo.mpt.sync.customer_withdrawal import (
    create_customer_withdrawal_termination_order,
)

MODULE = "swo_aws_extension.swo.mpt.sync.customer_withdrawal"


@pytest.fixture
def mock_create_termination_order(mocker):
    return mocker.patch(
        f"{MODULE}.create_termination_order", autospec=True, return_value={"id": "ORD-1"}
    )


def test_creates_order_for_master_payer_subscription(mpt_client, mock_create_termination_order):
    agreement = {
        "id": "AGR-1",
        "externalIds": {"vendor": "111111111111"},
        "subscriptions": [
            {"id": "SUB-LINKED", "externalIds": {"vendor": "222222222222"}, "status": "Active"},
            {"id": "SUB-MASTER", "externalIds": {"vendor": "111111111111"}, "status": "Active"},
        ],
    }

    result = create_customer_withdrawal_termination_order(mpt_client, agreement)

    assert result == {"id": "ORD-1"}
    mock_create_termination_order.assert_called_once_with(mpt_client, "AGR-1", ["SUB-MASTER"])


def test_skips_agreement_without_open_master_payer_subscription(
    mpt_client, mock_create_termination_order
):
    agreement = {
        "id": "AGR-1",
        "externalIds": {"vendor": "111111111111"},
        "subscriptions": [
            {"id": "SUB-MASTER", "externalIds": {"vendor": "111111111111"}, "status": "Terminated"}
        ],
    }

    result = create_customer_withdrawal_termination_order(mpt_client, agreement)

    assert result is None
    mock_create_termination_order.assert_not_called()


def test_skips_agreement_without_master_payer_id(mpt_client, mock_create_termination_order):
    agreement = {
        "id": "AGR-1",
        "externalIds": {},
        "subscriptions": [{"id": "SUB-NO-VENDOR", "externalIds": {}, "status": "Active"}],
    }

    result = create_customer_withdrawal_termination_order(mpt_client, agreement)

    assert result is None
    mock_create_termination_order.assert_not_called()


@pytest.mark.parametrize(
    "closed_status",
    [SubscriptionStatus.TERMINATED, SubscriptionStatus.TERMINATING, SubscriptionStatus.EXPIRED],
)
def test_skips_closed_master_payer_subscription(
    mpt_client, mock_create_termination_order, closed_status
):
    agreement = {
        "id": "AGR-1",
        "externalIds": {"vendor": "111111111111"},
        "subscriptions": [
            {
                "id": "SUB-MASTER",
                "externalIds": {"vendor": "111111111111"},
                "status": closed_status.value,
            }
        ],
    }

    result = create_customer_withdrawal_termination_order(mpt_client, agreement)

    assert result is None
    mock_create_termination_order.assert_not_called()
