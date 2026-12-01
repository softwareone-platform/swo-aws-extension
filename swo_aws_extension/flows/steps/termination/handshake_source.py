from collections.abc import Callable

from swo_aws_extension.flows.order import TerminateContext
from swo_aws_extension.parameters import get_relationship_id

type HandshakeSource = Callable[[TerminateContext], list[dict]]


def list_relationship_handshakes(context: TerminateContext) -> list[dict]:
    """Return the start service period handshakes on the relationship of the order.

    One paged Partner Central call returns every handshake on the relationship. The scenario
    detection filters the fixed commitments and the handshake of the order from this list.
    """
    relationship_id = get_relationship_id(context.order)
    if not relationship_id:
        return []
    return context.aws_apn_client.get_channel_handshakes_by_resource(relationship_id)
