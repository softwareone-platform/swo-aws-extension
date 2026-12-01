import importlib

import pytest

termination_parameters = importlib.import_module("migrations.20261201120000_termination_parameters")

TERMINATION_PARAMETER_IDS = (
    "terminationScenario",
    "terminationPhase",
    "crmRemovalRequestTicketId",
    "offboardExecutionArn",
)


@pytest.fixture
def mock_mpt_client(mocker):
    return mocker.MagicMock()


@pytest.fixture
def mock_agreements_service(mock_mpt_client):
    return mock_mpt_client.commerce.agreements


@pytest.fixture
def mock_product_parameters_service(mock_mpt_client):
    return mock_mpt_client.catalog.products.parameters.return_value


@pytest.fixture
def migration(mock_mpt_client, monkeypatch):
    monkeypatch.setenv("MPT_PRODUCTS_IDS", "PRD-1111-1111")
    migration = termination_parameters.Migration()
    migration.mpt_client = mock_mpt_client
    return migration


def _set_product_parameters(product_parameters_service, product_parameters):
    filtered_service = product_parameters_service.filter.return_value.filter.return_value
    filtered_service.select.return_value.iterate.return_value = product_parameters


def _set_agreements(mocker, agreements_service, agreements):
    selected_service = agreements_service.filter.return_value.select.return_value
    selected_service.iterate.return_value = [
        mocker.Mock(to_dict=mocker.Mock(return_value=agreement)) for agreement in agreements
    ]


def test_run_selects_active_and_updating_agreements(
    mocker, migration, mock_agreements_service, mock_product_parameters_service
):
    _set_product_parameters(mock_product_parameters_service, [{"id": "PAR-1"}])
    _set_agreements(mocker, mock_agreements_service, [])

    migration.run()  # act

    query = mock_agreements_service.filter.call_args.args[0]
    assert str(query) == ("and(eq(product.id,'PRD-1111-1111'),in(status,('Active','Updating')))")


def test_run_adds_missing_parameters_to_agreement(
    mocker, migration, mock_agreements_service, mock_product_parameters_service
):
    _set_product_parameters(mock_product_parameters_service, [{"id": "PAR-1"}])
    _set_agreements(
        mocker,
        mock_agreements_service,
        [{"id": "AGR-1", "status": "Updating", "parameters": {"fulfillment": []}}],
    )

    migration.run()  # act

    mock_agreements_service.update.assert_called_once_with(
        "AGR-1",
        {
            "parameters": {
                "fulfillment": [
                    {"externalId": external_id, "value": ""}
                    for external_id in TERMINATION_PARAMETER_IDS
                ]
            }
        },
    )


def test_run_skips_agreement_with_parameters(
    mocker, migration, mock_agreements_service, mock_product_parameters_service
):
    _set_product_parameters(mock_product_parameters_service, [{"id": "PAR-1"}])
    fulfillment = [{"externalId": external_id} for external_id in TERMINATION_PARAMETER_IDS]
    _set_agreements(
        mocker,
        mock_agreements_service,
        [{"id": "AGR-1", "status": "Active", "parameters": {"fulfillment": fulfillment}}],
    )

    migration.run()  # act

    mock_agreements_service.update.assert_not_called()


def test_run_creates_missing_product_parameters(
    mocker, migration, mock_agreements_service, mock_product_parameters_service
):
    _set_product_parameters(mock_product_parameters_service, [])
    _set_agreements(mocker, mock_agreements_service, [])

    migration.run()  # act

    create_calls = mock_product_parameters_service.create.call_args_list
    assert [call.args[0]["externalId"] for call in create_calls] == list(TERMINATION_PARAMETER_IDS)


def test_run_without_products(migration, mock_mpt_client, monkeypatch):
    monkeypatch.setenv("MPT_PRODUCTS_IDS", "")

    migration.run()  # act

    mock_mpt_client.catalog.products.parameters.assert_not_called()
