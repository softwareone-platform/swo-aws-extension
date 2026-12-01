import logging
from typing import Any

from mpt_extension_sdk.mpt_http.base import MPTClient

from swo_aws_extension.constants import CLOSED_SUBSCRIPTION_STATUSES
from swo_aws_extension.swo.mpt.order import create_termination_order

logger = logging.getLogger(__name__)


def create_customer_withdrawal_termination_order(
    mpt_client: MPTClient, agreement: dict[str, Any]
) -> dict[str, Any] | None:
    """Create the termination order of the master payer subscription of the agreement.

    The master payer subscription is the subscription with the vendor ID of the agreement.

    Returns:
        The created order, or None when the agreement has no master payer ID or no open
        master payer subscription.
    """
    master_payer_id = agreement.get("externalIds", {}).get("vendor")
    if not master_payer_id:
        logger.warning(
            "%s - Agreement has no master payer ID. No termination order created",
            agreement.get("id"),
        )
        return None
    master_subscription = next(
        (
            subscription
            for subscription in agreement.get("subscriptions", [])
            if subscription.get("externalIds", {}).get("vendor") == master_payer_id
            and subscription.get("status") not in CLOSED_SUBSCRIPTION_STATUSES
        ),
        None,
    )
    if not master_subscription:
        logger.warning("%s - No open master payer subscription to terminate", agreement.get("id"))
        return None
    order = create_termination_order(mpt_client, agreement["id"], [master_subscription["id"]])
    logger.info(
        "%s - Termination order %s created for the customer withdrawal",
        agreement["id"],
        order.get("id"),
    )
    return order
