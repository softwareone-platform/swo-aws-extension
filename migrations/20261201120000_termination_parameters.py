import logging
import os
from collections.abc import Mapping
from itertools import starmap
from typing import Any

from mpt_api_client.rql.query_builder import RQLQuery
from mpt_tool.migration import SchemaBaseMigration
from mpt_tool.migration.mixins import MPTAPIClientMixin

logger = logging.getLogger(__name__)


def _hidden_text_parameter(
    name: str, external_id: str, description: str, display_order: int
) -> dict[str, Any]:
    return {
        "name": name,
        "scope": "Agreement",
        "phase": "Fulfillment",
        "context": "None",
        "description": description,
        "multiple": False,
        "externalId": external_id,
        "displayOrder": display_order,
        "constraints": {"hidden": True, "readonly": False, "required": False},
        "options": {
            "placeholderText": name,
            "hintText": name,
        },
        "type": "SingleLineText",
        "status": "Active",
    }


_TERMINATION_PARAMETER_ROWS = (
    (
        "Termination Scenario",
        "terminationScenario",
        "Termination scenario that the termination order detected",
        170,
    ),
    ("Termination Phase", "terminationPhase", "Current phase of the termination order", 180),
    (
        "CRM Removal Request Ticket ID",
        "crmRemovalRequestTicketId",
        "CRM ticket that asks MCoE to remove the 1 year commitment",
        190,
    ),
    (
        "Offboard Execution ARN",
        "offboardExecutionArn",
        "Cloud Orchestrator execution ARNs of the customer offboarding",
        200,
    ),
)

_termination_parameters = tuple(starmap(_hidden_text_parameter, _TERMINATION_PARAMETER_ROWS))

_AGREEMENT_STATUSES_TO_MIGRATE = ("Active", "Updating")


class Migration(SchemaBaseMigration, MPTAPIClientMixin):
    """Migration to add the termination agreement fulfillment parameters."""

    def run(self) -> None:
        """Run the migration."""
        raw_ids = os.environ["MPT_PRODUCTS_IDS"].replace(" ", "").split(",")
        product_ids = list(filter(None, raw_ids))
        logger.info(
            "Starting migration 20261201120000_termination_parameters for %s product(s)",
            len(product_ids),
        )

        if not product_ids:
            logger.info("No product IDs found in MPT_PRODUCTS_IDS; nothing to migrate")

        for product_id in product_ids:
            self._migrate_product(product_id)

        logger.info("Migration 20261201120000_termination_parameters finished")

    def _migrate_product(self, product_id: str) -> None:
        logger.info("Migrating product '%s'", product_id)

        for parameter_data in _termination_parameters:
            existing = self._get_product_parameter(product_id, parameter_data["externalId"])
            self._ensure_parameter(product_id, existing, parameter_data)
        self._migrate_agreements(product_id)

    def _migrate_agreements(self, product_id: str) -> None:
        logger.info("Migrating agreements for product '%s'", product_id)
        # Updating covers the agreements with a termination order in flight.
        query = RQLQuery(product__id=product_id) & RQLQuery(
            status__in=_AGREEMENT_STATUSES_TO_MIGRATE
        )
        agreements = list(
            self.mpt_client.commerce.agreements.filter(query).select("+parameters").iterate()
        )
        logger.info(
            "Found %s active or updating agreement(s) for product '%s'",
            len(agreements),
            product_id,
        )
        for agreement in agreements:
            self._ensure_agreement_parameters(agreement.to_dict())

    def _ensure_agreement_parameters(self, agreement: dict[str, Any]) -> None:
        agreement_id = agreement["id"]
        fulfillment_params = agreement.get("parameters", {}).get("fulfillment", [])
        present_ids = {parameter.get("externalId") for parameter in fulfillment_params}
        missing_ids = [
            parameter_data["externalId"]
            for parameter_data in _termination_parameters
            if parameter_data["externalId"] not in present_ids
        ]
        if not missing_ids:
            logger.info(
                "Termination parameters already exist for agreement '%s'; skipping",
                agreement_id,
            )
            return
        logger.info("Adding parameters %s to agreement '%s'", missing_ids, agreement_id)
        self.mpt_client.commerce.agreements.update(
            agreement_id,
            {
                "parameters": {
                    "fulfillment": [
                        {"externalId": external_id, "value": ""} for external_id in missing_ids
                    ]
                }
            },
        )

    def _ensure_parameter(
        self,
        product_id: str,
        existing_parameter: Any | None,
        parameter_data: Mapping[str, Any],
    ) -> None:
        external_id = parameter_data["externalId"]
        if existing_parameter:
            logger.info(
                "Parameter '%s' already exists for product '%s'; skipping",
                external_id,
                product_id,
            )
            return

        logger.info("Creating parameter '%s' for product '%s'", external_id, product_id)
        self._create_product_parameter(product_id, parameter_data)

    def _get_product_parameter(self, product_id: str, external_id: str) -> Any | None:
        product_parameters_service = self.mpt_client.catalog.products.parameters(product_id)
        parameter_query = RQLQuery(externalId=external_id)
        status_query = RQLQuery(status="Active")
        product_parameters = list(
            product_parameters_service
            .filter(parameter_query)
            .filter(status_query)
            .select()
            .iterate()
        )
        if product_parameters:
            return product_parameters[0]
        return None

    def _create_product_parameter(self, product_id: str, parameter_data: Mapping[str, Any]) -> None:
        logger.info(
            "Creating product parameter '%s' for product '%s'",
            parameter_data.get("externalId"),
            product_id,
        )
        product_parameters_service = self.mpt_client.catalog.products.parameters(product_id)
        product_parameters_service.create(parameter_data)
