import logging
from typing import override

from mpt_extension_sdk.mpt_http.base import MPTClient
from mpt_extension_sdk.mpt_http.mpt import get_agreement, terminate_subscription
from mpt_extension_sdk.mpt_http.wrap_http_error import MPTError

from swo_aws_extension.constants import CLOSED_SUBSCRIPTION_STATUSES, TerminationPhaseEnum
from swo_aws_extension.flows.order import TerminateContext
from swo_aws_extension.flows.steps.errors import UnexpectedStopError
from swo_aws_extension.flows.steps.termination.phase import TerminationPhaseStep

logger = logging.getLogger(__name__)

TERMINATION_REASON = "AWS billing transfer terminated"


class TerminateLinkedAccountSubscriptions(TerminationPhaseStep):
    """Terminates the linked account subscriptions of the agreement.

    The termination order holds only the master payer subscription. The platform completes
    that subscription with the order. The linked account subscriptions stay open, so this
    step terminates them. A retried run skips the subscriptions that are already closed.
    """

    phase = TerminationPhaseEnum.TERMINATE_LINKED_SUBSCRIPTIONS
    next_phase = TerminationPhaseEnum.COMPLETE_ORDER

    @override
    def process(self, client: MPTClient, context: TerminateContext) -> None:
        agreement_id = context.agreement.get("id")
        try:
            self._terminate_linked_subscriptions(client, context, agreement_id)
        except MPTError as error:
            raise UnexpectedStopError(
                "Linked account subscriptions termination",
                f"{context.order_id} - Failed to terminate the subscriptions of agreement"
                f" {agreement_id}: {error}",
            ) from error

    def _terminate_linked_subscriptions(
        self, client: MPTClient, context: TerminateContext, agreement_id: str
    ) -> None:
        agreement = get_agreement(client, agreement_id)
        for subscription in agreement.get("subscriptions", []):
            self._terminate_linked_subscription(client, context, subscription)

    def _terminate_linked_subscription(
        self, client: MPTClient, context: TerminateContext, subscription: dict
    ) -> None:
        vendor_id = subscription.get("externalIds", {}).get("vendor")
        if vendor_id == context.master_payer_account_id:
            return
        if subscription.get("status") in CLOSED_SUBSCRIPTION_STATUSES:
            return
        terminate_subscription(client, subscription["id"], TERMINATION_REASON)
        logger.info(
            "%s - Linked account subscription %s terminated", context.order_id, subscription["id"]
        )
