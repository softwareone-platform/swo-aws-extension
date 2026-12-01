import copy
import functools
import logging
from decimal import Decimal, InvalidOperation
from typing import Any

from mpt_extension_sdk.mpt_http.utils import find_first

from swo_aws_extension.constants import (
    FulfillmentParametersEnum,
    MigrationOrderEnum,
    OrderParametersEnum,
    ParamPhasesEnum,
)

logger = logging.getLogger(__name__)

MAX_PLS_CHARGE_PERCENTAGE = Decimal(100)


def get_parameter(parameter_phase: str, param_external_id: str, source: dict[str, Any]) -> dict:
    """Returns a parameter of a given phase by its external identifier."""
    return find_first(
        lambda elem: elem.get("externalId") == param_external_id,
        source["parameters"][parameter_phase],
        default={},
    )


get_ordering_parameter = functools.partial(get_parameter, ParamPhasesEnum.ORDERING.value)

get_fulfillment_parameter = functools.partial(get_parameter, ParamPhasesEnum.FULFILLMENT.value)


class MissingFulfillmentParameterError(Exception):
    """The order has no fulfillment parameter with the external id."""

    def __init__(self, external_id: str) -> None:
        self.external_id = external_id
        super().__init__(f"Fulfillment parameter '{external_id}' is missing on the order")


def get_missing_fulfillment_parameters(
    source: dict[str, Any], external_ids: tuple[str, ...]
) -> list[str]:
    """Return the external ids from the external_ids that the source has no parameter for."""
    return [
        external_id
        for external_id in external_ids
        if not get_fulfillment_parameter(external_id, source)
    ]


def _set_existing_fulfillment_parameter(
    order: dict[str, Any], external_id: str, parameter_value: str
) -> dict[str, Any]:
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(external_id, updated_order)
    if not fulfillment_param:
        raise MissingFulfillmentParameterError(external_id)
    fulfillment_param["value"] = parameter_value
    return updated_order


def get_mpa_account_id(source: dict[str, Any]) -> str | None:
    """Get the Master Payer Account ID from the ordering parameter or None if it is not set."""
    ordering_param = get_ordering_parameter(
        OrderParametersEnum.MASTER_PAYER_ACCOUNT_ID.value,
        source,
    )
    return ordering_param.get("value", None)


def set_mpa_account_id(order: dict[str, Any], mpa_account_id: str) -> dict[str, Any]:
    """Set the Master Payer Account ID on the ordering parameters."""
    updated_order = copy.deepcopy(order)
    ordering_param = get_ordering_parameter(
        OrderParametersEnum.MASTER_PAYER_ACCOUNT_ID.value,
        updated_order,
    )
    ordering_param["value"] = mpa_account_id
    return updated_order


def set_ordering_parameter_error(order: dict, param_external_id: str, error: dict) -> dict:
    """
    Set a validation error on an ordering parameter.

    Args:
        order (dict): The order that contains the parameter.
        param_external_id (str): The external identifier of the parameter.
        error (dict): The error (id, message) that must be set.

    Returns:
        dict: The order updated.
    """
    updated_order = copy.deepcopy(order)
    parameter = get_ordering_parameter(
        param_external_id,
        updated_order,
    )
    parameter["error"] = error

    return set_order_parameter_constraints(
        updated_order,
        param_external_id,
        constraints={
            "hidden": False,
            "required": True,
        },
    )


def get_phase(source: dict[str, Any]) -> str | None:
    """Get the phase from the fulfillment parameter or an empty string if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.PHASE.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_phase(order: dict[str, Any], phase: str) -> dict[str, Any]:
    """Set the phase on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.PHASE.value,
        updated_order,
    )
    fulfillment_param["value"] = phase
    return updated_order


def get_account_type(source: dict[str, Any]) -> str | None:
    """Get the account type from the ordering parameter or an empty string if it is not set."""
    ordering_param = get_ordering_parameter(
        OrderParametersEnum.ACCOUNT_TYPE.value,
        source,
    )
    return ordering_param.get("value", None)


def get_support_type(source: dict[str, Any]) -> str | None:
    """Get the support type from the ordering parameter or an empty string if it is not set."""
    ordering_param = get_ordering_parameter(
        OrderParametersEnum.SUPPORT_TYPE.value,
        source,
    )
    return ordering_param.get("value", None)


def set_responsibility_transfer_id(order: dict[str, Any], transfer_id: str) -> dict[str, Any]:
    """Set the responsibility transfer ID on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.RESPONSIBILITY_TRANSFER_ID.value,
        updated_order,
    )
    fulfillment_param["value"] = transfer_id
    return updated_order


def get_responsibility_transfer_id(source: dict[str, Any]) -> str | None:
    """Get the Responsibility TransferID from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.RESPONSIBILITY_TRANSFER_ID.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_crm_onboard_ticket_id(order: dict[str, Any], ticket_id: str) -> dict[str, Any]:
    """Set the CRM onboard ticket ID on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_ONBOARD_TICKET_ID.value,
        updated_order,
    )
    fulfillment_param["value"] = ticket_id
    return updated_order


def get_crm_onboard_ticket_id(source: dict[str, Any]) -> str | None:
    """Get the CRM onboard ticket ID from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_ONBOARD_TICKET_ID.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_crm_new_account_ticket_id(order: dict[str, Any], ticket_id: str) -> dict[str, Any]:
    """Set the CRM new account ticket ID on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_NEW_ACCOUNT_TICKET_ID.value,
        updated_order,
    )
    fulfillment_param["value"] = ticket_id
    return updated_order


def get_crm_new_account_ticket_id(source: dict[str, Any]) -> str | None:
    """Get the CRM new account ticket ID from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_NEW_ACCOUNT_TICKET_ID.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_crm_customer_role_ticket_id(order: dict[str, Any], ticket_id: str) -> dict[str, Any]:
    """Set the CRM customer role ticket ID on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_CUSTOMER_ROLE_TICKET_ID,
        updated_order,
    )
    fulfillment_param["value"] = ticket_id
    return updated_order


def get_crm_customer_role_ticket_id(source: dict[str, Any]) -> str | None:
    """Get the customer role ticket ID from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_CUSTOMER_ROLE_TICKET_ID,
        source,
    )
    return fulfillment_param.get("value", None)


def get_technical_contact_info(source: dict[str, Any]) -> dict:
    """Get the technical contact information from the purchase context."""
    ordering_param = get_ordering_parameter(
        OrderParametersEnum.CONTACT,
        source,
    )
    return ordering_param.get("value", {})


def get_formatted_technical_contact(source: dict[str, Any]) -> dict[str, str]:
    """Get formatted technical contact information for CRM tickets."""
    contact = get_technical_contact_info(source)
    first_name = contact.get("firstName", "")
    last_name = contact.get("lastName", "")
    full_name = f"{first_name} {last_name}".strip()
    phone = contact.get("phone", "")
    if isinstance(phone, dict):
        phone = f"{phone.get('prefix', '')}{phone.get('number', '')}"
    return {
        "name": full_name or "N/A",
        "email": contact.get("email") or "N/A",
        "phone": phone or "N/A",
    }


def get_formatted_supplementary_services(source: dict[str, Any]) -> str:
    """Get formatted supplementary services as comma-separated string."""
    services = get_supplementary_services(source)
    return ", ".join(services) if services else "None"


def get_order_account_name(source: dict[str, Any]) -> str | None:
    """Get the account name from the ordering parameter or None if it is not set."""
    ordering_param = get_ordering_parameter(
        OrderParametersEnum.ORDER_ACCOUNT_NAME,
        source,
    )
    return ordering_param.get("value", None)


def get_order_account_email(source: dict[str, Any]) -> str | None:
    """Get the account email from the ordering parameter or None if it is not set."""
    ordering_param = get_ordering_parameter(
        OrderParametersEnum.ORDER_ACCOUNT_EMAIL,
        source,
    )
    return ordering_param.get("value", None)


def set_order_parameter_constraints(
    order: dict, param_external_id: str, *, constraints: dict
) -> dict:
    """Sets ordering parameter constraints."""
    updated_order = copy.deepcopy(order)
    parameter_to_change = get_ordering_parameter(
        param_external_id,
        updated_order,
    )
    updated_constraints = parameter_to_change.get("constraints", {}) or {}
    updated_constraints.update(constraints)
    parameter_to_change["constraints"] = updated_constraints

    return updated_order


def set_order_parameter_value(order: dict, parameter_id: str, parameter_value: Any) -> dict:
    """Set the value of a parameter in the order."""
    updated_order = copy.deepcopy(order)
    order_param = get_ordering_parameter(
        parameter_id,
        updated_order,
    )
    order_param["value"] = parameter_value

    return updated_order


def reset_ordering_parameters(order: dict, list_parameters: list) -> dict:
    """Reset the ordering parameters to None and hide/make them readonly/not required."""
    updated_order = copy.deepcopy(order)
    for parameter_id in list_parameters:
        updated_order = set_order_parameter_value(updated_order, parameter_id, None)
        updated_order = set_order_parameter_constraints(
            updated_order,
            parameter_id,
            constraints={"hidden": True, "required": False, "readonly": False},
        )

    return updated_order


def reset_ordering_parameters_error(order: dict) -> dict:
    """Reset errors for all ordering parameters."""
    updated_order = copy.deepcopy(order)

    for order_param in updated_order["parameters"][ParamPhasesEnum.ORDERING.value]:
        order_param["error"] = None

    return updated_order


def set_customer_roles_deployed(order: dict, deployed: str) -> dict:
    """Set the customer roles deployed flag on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CUSTOMER_ROLES_DEPLOYED.value,
        updated_order,
    )
    fulfillment_param["value"] = deployed
    return updated_order


def get_customer_roles_deployed(source: dict[str, Any]) -> str | None:
    """Get the customer roles deployed flag from the fulfillment parameter."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CUSTOMER_ROLES_DEPLOYED.value,
        source,
    )
    return fulfillment_param.get("value", "")


def get_supplementary_services(source: dict[str, Any]) -> str | None:
    """Get the supplementary services from the ordering parameter or None if it is not set."""
    ordering_param = get_ordering_parameter(
        OrderParametersEnum.SUPPLEMENTARY_SERVICES.value,
        source,
    )
    return ordering_param.get("value", None)


def set_billing_group_arn(order: dict, billing_group_arn: str) -> dict[str, Any]:
    """Set the billing group ARN on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.BILLING_GROUP_ARN.value,
        updated_order,
    )
    fulfillment_param["value"] = billing_group_arn
    return updated_order


def get_billing_group_arn(source: dict[str, Any]) -> str | None:
    """Get the billing group ARN from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.BILLING_GROUP_ARN.value,
        source,
    )
    return fulfillment_param.get("value", None)


def get_relationship_id(source: dict[str, Any]) -> str | None:
    """Get the relationship ID from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.RELATIONSHIP_ID.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_relationship_id(order: dict, relationship_id: str) -> dict[str, Any]:
    """Set the relationship ID on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.RELATIONSHIP_ID.value,
        updated_order,
    )
    fulfillment_param["value"] = relationship_id
    return updated_order


def get_channel_handshake_id(source: dict[str, Any]) -> str | None:
    """Get the channel handshake ID from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CHANNEL_HANDSHAKE_ID.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_channel_handshake_id(order: dict, handshake_id: str) -> dict[str, Any]:
    """Set the channel handshake ID on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CHANNEL_HANDSHAKE_ID.value,
        updated_order,
    )
    fulfillment_param["value"] = handshake_id
    return updated_order


def get_channel_handshake_approval_status(source: dict[str, Any]) -> str | None:
    """Get the channel handshake approved flag from the fulfillment parameter."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CHANNEL_HANDSHAKE_APPROVED.value,
        source,
    )
    return fulfillment_param.get("value", "")


def set_channel_handshake_approved(order: dict, approved: str) -> dict[str, Any]:
    """Set the channel handshake approved flag on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CHANNEL_HANDSHAKE_APPROVED.value,
        updated_order,
    )
    fulfillment_param["value"] = approved
    return updated_order


def get_crm_pls_ticket_id(source: dict[str, Any]) -> str | None:
    """Get the CRM PLS ticket ID from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_PLS_TICKET_ID.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_crm_pls_ticket_id(order: dict, ticket_id: str) -> dict[str, Any]:
    """Set the CRM PLS ticket ID on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_PLS_TICKET_ID,
        updated_order,
    )
    fulfillment_param["value"] = ticket_id
    return updated_order


def get_crm_order_failed_ticket_id(source: dict[str, Any]) -> str | None:
    """Get the CRM order fail ticket ID from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_ORDER_FAILED_TICKET_ID.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_crm_order_failed_ticket_id(order: dict, ticket_id: str) -> dict[str, Any]:
    """Set the CRM order failed ticket ID on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_ORDER_FAILED_TICKET_ID,
        updated_order,
    )
    fulfillment_param["value"] = ticket_id
    return updated_order


def get_crm_terminate_order_ticket_id(source: dict[str, Any]) -> str | None:
    """Get the CRM terminate order ticket ID from the fulfillment parameter."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_TERMINATE_ORDER_TICKET_ID.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_crm_terminate_order_ticket_id(order: dict, ticket_id: str) -> dict[str, Any]:
    """Set the CRM terminate order ticket ID on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_TERMINATE_ORDER_TICKET_ID,
        updated_order,
    )
    fulfillment_param["value"] = ticket_id
    return updated_order


def set_fulfillment_parameter_value(
    order: dict, parameter_id, parameter_value: str
) -> dict[str, Any]:
    """Set the value of a fulfillment parameter."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        parameter_id,
        updated_order,
    )
    fulfillment_param["value"] = parameter_value
    return updated_order


def get_pls_discount(source: dict[str, Any]) -> str | None:
    """Get the PLS discount from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.PLS_DISCOUNT.value,
        source,
    )
    return fulfillment_param.get("value", None)


def get_pls_charge_percentage(source: dict[str, Any]) -> Decimal | None:
    """Get the PLS charge percentage of the agreement.

    Returns None when the fulfillment parameter is missing, empty or not a number
    between 0 and 100, so the caller falls back to the default percentage.
    """
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.PLS_CHARGE_PERCENTAGE.value,
        source,
    )
    raw_value = fulfillment_param.get("value")
    if raw_value is None or not str(raw_value).strip():
        return None
    try:
        percentage = Decimal(str(raw_value).strip())
    except InvalidOperation:
        percentage = None
    if (
        percentage is None
        or not percentage.is_finite()
        or not 0 <= percentage <= MAX_PLS_CHARGE_PERCENTAGE
    ):
        logger.warning(
            "Invalid PLS charge percentage '%s' in agreement %s, using the default",
            raw_value,
            source.get("id"),
        )
        return None
    return percentage


def get_service_discount(source: dict[str, Any]) -> str | None:
    """Get the service discount from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.SERVICE_DISCOUNT.value,
        source,
    )
    return fulfillment_param.get("value", None)


def get_support_discount(source: dict[str, Any]) -> str | None:
    """Get the support discount from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.SUPPORT_DISCOUNT.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_execution_arn(order: dict, execution_arn: str) -> dict[str, Any]:
    """Set the execution ARN on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.EXECUTION_ARN.value,
        updated_order,
    )
    fulfillment_param["value"] = execution_arn
    return updated_order


def get_execution_arn(source: dict[str, Any]) -> str | None:
    """Get the execution ARN from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.EXECUTION_ARN.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_feature_version_deployment_error_notified(order: dict, notified: str) -> dict[str, Any]:
    """Set the feature version deployment error notified flag on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.FEATURE_VERSION_DEPLOYMENT_ERROR_NOTIFIED.value,
        updated_order,
    )
    fulfillment_param["value"] = notified
    return updated_order


def get_feature_version_deployment_error_notified(source: dict[str, Any]) -> str | None:
    """Get the feature version deployment error notified flag from the fulfillment parameter."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.FEATURE_VERSION_DEPLOYMENT_ERROR_NOTIFIED.value,
        source,
    )
    return fulfillment_param.get("value", None)


def get_cco_contract_number(source: dict[str, Any]) -> str | None:
    """Get the CCO contract number from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CCO_CONTRACT_NUMBER.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_cco_contract_number(order: dict, contract_number: str) -> dict[str, Any]:
    """Set the CCO contract number on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CCO_CONTRACT_NUMBER.value,
        updated_order,
    )
    fulfillment_param["value"] = contract_number
    return updated_order


def get_erp_project_no(source: dict[str, Any]) -> str | None:
    """Get the ERP project number from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.ERP_PROJECT_NO.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_erp_project_no(order: dict, erp_project_no: str) -> dict[str, Any]:
    """Set the ERP project number on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.ERP_PROJECT_NO.value,
        updated_order,
    )
    fulfillment_param["value"] = erp_project_no
    return updated_order


def get_termination_date(source: dict[str, Any]) -> str | None:
    """Get the termination date from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.TERMINATION_DATE.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_termination_date(order: dict, termination_date: str) -> dict[str, Any]:
    """Set the termination date on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.TERMINATION_DATE.value,
        updated_order,
    )
    fulfillment_param["value"] = termination_date
    return updated_order


def get_relationship_end_date(source: dict[str, Any]) -> str | None:
    """Get the relationship end date from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.RELATIONSHIP_END_DATE.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_relationship_end_date(order: dict, end_date: str) -> dict[str, Any]:
    """Set the relationship end date on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.RELATIONSHIP_END_DATE.value,
        updated_order,
    )
    fulfillment_param["value"] = end_date
    return updated_order


def get_split_billing_policy(source: dict[str, Any]) -> str | None:
    """Get the split billing policy from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.SPLIT_BILLING_POLICY.value,
        source,
    )
    return fulfillment_param.get("value", None)


def get_service_discount_type(source: dict[str, Any]) -> str | None:
    """Get the service discount type from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.SERVICE_DISCOUNT_TYPE.value,
        source,
    )
    return fulfillment_param.get("value", None)


def get_migration(source: dict[str, Any]) -> str | list[str] | None:
    """Get the raw value of the migration ordering parameter or None if it is not set."""
    ordering_param = get_ordering_parameter(
        OrderParametersEnum.IS_MIGRATION.value,
        source,
    )
    return ordering_param.get("value", None)


def is_migration_order(source: dict[str, Any]) -> bool:
    """
    Check whether the vendor-only migration ordering parameter marks the order as a migration.

    The parameter is set by the Migration Orders extension. The product defines it as a
    choice with a single value, defaulting to no; a checkbox list of checked option values
    is accepted as well.

    Args:
        source: The order or agreement that contains the ordering parameters.

    Returns:
        True when the migration parameter is set to yes, False otherwise.
    """
    migration_value = get_migration(source)
    if isinstance(migration_value, list):
        return MigrationOrderEnum.YES.value in migration_value
    return migration_value == MigrationOrderEnum.YES.value


def get_crm_migration_ticket_id(source: dict[str, Any]) -> str | None:
    """Get the CRM migration ticket ID from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_MIGRATION_TICKET_ID.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_crm_migration_ticket_id(order: dict[str, Any], ticket_id: str) -> dict[str, Any]:
    """Set the CRM migration ticket ID on the fulfillment parameters."""
    updated_order = copy.deepcopy(order)
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_MIGRATION_TICKET_ID.value,
        updated_order,
    )
    fulfillment_param["value"] = ticket_id
    return updated_order


def get_termination_scenario(source: dict[str, Any]) -> str | None:
    """Get the termination scenario from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.TERMINATION_SCENARIO.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_termination_scenario(order: dict[str, Any], scenario: str) -> dict[str, Any]:
    """Set the termination scenario on the fulfillment parameters.

    This function MUST raise `MissingFulfillmentParameterError` when the order has no parameter.
    """
    return _set_existing_fulfillment_parameter(
        order, FulfillmentParametersEnum.TERMINATION_SCENARIO.value, scenario
    )


def get_termination_phase(source: dict[str, Any]) -> str | None:
    """Get the termination phase from the fulfillment parameter or None if it is not set."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.TERMINATION_PHASE.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_termination_phase(order: dict[str, Any], phase: str) -> dict[str, Any]:
    """Set the termination phase on the fulfillment parameters.

    This function MUST raise `MissingFulfillmentParameterError` when the order has no parameter.
    """
    return _set_existing_fulfillment_parameter(
        order, FulfillmentParametersEnum.TERMINATION_PHASE.value, phase
    )


def get_crm_removal_request_ticket_id(source: dict[str, Any]) -> str | None:
    """Get the CRM removal request ticket ID from the fulfillment parameter."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.CRM_REMOVAL_REQUEST_TICKET_ID.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_crm_removal_request_ticket_id(order: dict[str, Any], ticket_id: str) -> dict[str, Any]:
    """Set the CRM removal request ticket id on the fulfillment parameters.

    This function MUST raise `MissingFulfillmentParameterError` when the order has no parameter.
    """
    return _set_existing_fulfillment_parameter(
        order, FulfillmentParametersEnum.CRM_REMOVAL_REQUEST_TICKET_ID.value, ticket_id
    )


def get_offboard_execution_arn(source: dict[str, Any]) -> str | None:
    """Get the offboard execution ARN from the fulfillment parameter."""
    fulfillment_param = get_fulfillment_parameter(
        FulfillmentParametersEnum.OFFBOARD_EXECUTION_ARN.value,
        source,
    )
    return fulfillment_param.get("value", None)


def set_offboard_execution_arn(order: dict[str, Any], execution_arn: str) -> dict[str, Any]:
    """Set the offboard execution ARN on the fulfillment parameters.

    This function MUST raise `MissingFulfillmentParameterError` when the order has no parameter.
    """
    return _set_existing_fulfillment_parameter(
        order, FulfillmentParametersEnum.OFFBOARD_EXECUTION_ARN.value, execution_arn
    )
