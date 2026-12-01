from swo_aws_extension.flows.steps.termination.handshake_source import (
    list_relationship_handshakes,
)


def test_lists_handshakes_of_relationship(terminate_context_factory, mock_aws_apn_client):
    context = terminate_context_factory(relationship_id="rel-1")
    mock_aws_apn_client.get_channel_handshakes_by_resource.return_value = [{"id": "ch-1"}]

    result = list_relationship_handshakes(context)

    assert result == [{"id": "ch-1"}]
    mock_aws_apn_client.get_channel_handshakes_by_resource.assert_called_once_with("rel-1")


def test_without_relationship_skips_aws(terminate_context_factory, mock_aws_apn_client):
    context = terminate_context_factory(relationship_id="")

    result = list_relationship_handshakes(context)

    assert result == []
    mock_aws_apn_client.get_channel_handshakes_by_resource.assert_not_called()
