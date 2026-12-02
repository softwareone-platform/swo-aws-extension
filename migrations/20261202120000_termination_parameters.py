import logging
import os
from collections.abc import Mapping
from typing import Any

from mpt_api_client.exceptions import MPTError
from mpt_api_client.rql.query_builder import RQLQuery
from mpt_tool.migration import SchemaBaseMigration
from mpt_tool.migration.mixins import MPTAPIClientMixin

logger = logging.getLogger(__name__)

_MIGRATION_ID = "20261202120000_termination_parameters"
_CRM_COMMITMENT_TICKET_ID_EXTERNAL_ID = "crmCommitmentTicketId"
_OFFBOARD_EXECUTION_ARN_EXTERNAL_ID = "offboardExecutionArn"
_TERMINATION_PHASE_EXTERNAL_ID = "terminationPhase"
_AGREEMENT_STATUSES = ("Active", "Updating")

_crm_commitment_ticket_id_parameter = {
    "name": "CRM Commitment Ticket ID",
    "scope": "Agreement",
    "phase": "Fulfillment",
    "context": "None",
    "description": "ServiceNow ticket that asks MCoE to end the 1 year commitment",
    "multiple": False,
    "externalId": _CRM_COMMITMENT_TICKET_ID_EXTERNAL_ID,
    "displayOrder": 180,
    "constraints": {"hidden": True, "readonly": False, "required": False},
    "options": {
        "placeholderText": "CRM Commitment Ticket ID",
        "hintText": "CRM Commitment Ticket ID",
    },
    "type": "SingleLineText",
    "status": "Active",
}

_offboard_execution_arn_parameter = {
    "name": "Offboard Execution ARN",
    "scope": "Agreement",
    "phase": "Fulfillment",
    "context": "None",
    "description": "Cloud Orchestrator offboard execution ARNs, comma separated",
    "multiple": False,
    "externalId": _OFFBOARD_EXECUTION_ARN_EXTERNAL_ID,
    "displayOrder": 190,
    "constraints": {"hidden": True, "readonly": False, "required": False},
    "options": {
        "placeholderText": "Offboard Execution ARN",
        "hintText": "Offboard Execution ARN",
    },
    "type": "SingleLineText",
    "status": "Active",
}

_termination_phase_parameter = {
    "name": "Termination phase",
    "scope": "Agreement",
    "phase": "Fulfillment",
    "context": "None",
    "description": "Termination phase",
    "multiple": False,
    "externalId": _TERMINATION_PHASE_EXTERNAL_ID,
    "displayOrder": 200,
    "constraints": {"hidden": False, "readonly": False, "required": False},
    "options": {
        "placeholderText": "Termination phase",
        "description": "Termination phase",
        "hintText": "Termination phase",
        "optionsList": [
            {"label": "Process Fixed Commitment", "value": "processFixedCommitment"},
            {"label": "Process Notice Period", "value": "processNoticePeriod"},
            {"label": "Create Termination Ticket", "value": "createTerminationTicket"},
            {"label": "Wait Relationship End", "value": "waitRelationshipEnd"},
            {"label": "Offboard Customer", "value": "offboardCustomer"},
            {
                "label": "Delete Partner Central Relationship",
                "value": "deletePartnerCentralRelationship",
            },
            {"label": "Delete Billing Group", "value": "deleteBillingGroup"},
            {"label": "Complete Termination", "value": "completeTermination"},
        ],
    },
    "type": "DropDown",
    "status": "Active",
}

_new_parameters = (
    _crm_commitment_ticket_id_parameter,
    _offboard_execution_arn_parameter,
    _termination_phase_parameter,
)


class Migration(SchemaBaseMigration, MPTAPIClientMixin):
    """Migration to add the termination fulfillment parameters."""

    def run(self) -> None:
        """Run the migration."""
        raw_ids = os.environ["MPT_PRODUCTS_IDS"].replace(" ", "").split(",")
        product_ids = list(filter(None, raw_ids))
        logger.info("Starting migration %s for %s product(s)", _MIGRATION_ID, len(product_ids))

        if not product_ids:
            logger.info("No product IDs found in MPT_PRODUCTS_IDS; nothing to migrate")

        for product_id in product_ids:
            self._migrate_product(product_id)

        logger.info("Migration %s finished", _MIGRATION_ID)

    def _migrate_product(self, product_id: str) -> None:
        logger.info("Migrating product '%s'", product_id)

        for parameter_data in _new_parameters:
            existing = self._get_product_parameter(product_id, parameter_data["externalId"])
            self._ensure_parameter(product_id, existing, parameter_data)
        self._migrate_agreements(product_id)

    def _migrate_agreements(self, product_id: str) -> None:
        logger.info("Migrating agreements for product '%s'", product_id)
        query = RQLQuery(product__id=product_id) & RQLQuery(status__in=_AGREEMENT_STATUSES)
        agreements = list(
            self.mpt_client.commerce.agreements.filter(query).select("+parameters").iterate()
        )
        logger.info(
            "Found %s active or updating agreement(s) for product '%s'",
            len(agreements),
            product_id,
        )
        failed_agreement_ids = []
        for agreement in agreements:
            agreement_data = agreement.to_dict()
            try:
                self._ensure_agreement_parameters(agreement_data)
            except MPTError:
                logger.exception("Failed to update agreement '%s'", agreement_data["id"])
                failed_agreement_ids.append(agreement_data["id"])
        if failed_agreement_ids:
            raise RuntimeError(
                f"Agreements not migrated for product '{product_id}': {failed_agreement_ids}"
            )

    def _ensure_agreement_parameters(self, agreement: dict[str, Any]) -> None:
        agreement_id = agreement["id"]
        fulfillment_params = agreement.get("parameters", {}).get("fulfillment", [])
        present_external_ids = {parameter.get("externalId") for parameter in fulfillment_params}
        missing_external_ids = [
            parameter_data["externalId"]
            for parameter_data in _new_parameters
            if parameter_data["externalId"] not in present_external_ids
        ]
        if not missing_external_ids:
            logger.info(
                "Termination parameters already exist for agreement '%s'; skipping", agreement_id
            )
            return
        logger.info("Adding parameters %s to agreement '%s'", missing_external_ids, agreement_id)
        self.mpt_client.commerce.agreements.update(
            agreement_id,
            {
                "parameters": {
                    "fulfillment": [
                        {"externalId": external_id, "value": ""}
                        for external_id in missing_external_ids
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
        product_parameters_service = self.mpt_client.catalog.products.parameters(product_id)
        product_parameters_service.create(parameter_data)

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
