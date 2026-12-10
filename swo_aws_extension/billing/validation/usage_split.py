"""Split the Cost Explorer usage into the amounts the invoice summary does not carry."""

from swo_aws_extension.billing.generators.currency import (
    resolve_service_amount,
)
from swo_aws_extension.billing.generators.usage_credits import (
    get_support_service_names,
    is_usage_covered_by_credits,
)
from swo_aws_extension.billing.generators.usage_utils import USAGE_RECORD_TYPES
from swo_aws_extension.billing.models.invoice import OrganizationInvoice
from swo_aws_extension.billing.models.usage import (
    OrganizationUsageResult,
    ServiceMetric,
)
from swo_aws_extension.billing.validation.models import ServiceSplit
from swo_aws_extension.constants import AWSRecordTypeEnum

ENTERPRISE_SUPPORT_SERVICE = "AWS Support (Enterprise)"


def build_service_split(
    usage_result: OrganizationUsageResult,
    organization_invoice: OrganizationInvoice,
) -> ServiceSplit:
    """Aggregate support charges, their SPP discount and the discount bases per organization.

    Amounts are converted to the agreement currency with the same rule the journal
    lines use, so the split can be combined with the invoice totals.
    """
    split = ServiceSplit(usage_covered_by_credits=is_usage_covered_by_credits(usage_result))
    for account_usage in usage_result.usage_by_account.values():
        support_services = get_support_service_names(account_usage)
        for metric in account_usage.metrics:
            _accumulate(split, metric, organization_invoice, support_services)
    return split


def _accumulate(
    split: ServiceSplit,
    metric: ServiceMetric,
    organization_invoice: OrganizationInvoice,
    support_services: frozenset[str],
) -> None:
    amount = resolve_service_amount(
        metric.amount,
        organization_invoice.entities.get(metric.invoice_entity or ""),
    )
    if metric.record_type == AWSRecordTypeEnum.SUPPORT:
        _add_support(split, metric.service_name, amount)
    elif metric.record_type == AWSRecordTypeEnum.SOLUTION_PROVIDER_PROGRAM_DISCOUNT:
        _add_spp(split, metric.service_name, amount, support_services)
    elif metric.record_type in USAGE_RECORD_TYPES:
        split.usage_base += amount
    elif _is_usage_credit(metric, support_services):
        split.usage_credits += amount


def _is_usage_credit(metric: ServiceMetric, support_services: frozenset[str]) -> bool:
    if metric.record_type != AWSRecordTypeEnum.CREDIT:
        return False
    return metric.service_name not in support_services


def _add_support(split: ServiceSplit, service_name: str, amount) -> None:
    if service_name == ENTERPRISE_SUPPORT_SERVICE:
        split.enterprise_support_charge += amount
    else:
        split.resold_support_charge += amount


def _add_spp(
    split: ServiceSplit, service_name: str, amount, support_services: frozenset[str]
) -> None:
    if service_name == ENTERPRISE_SUPPORT_SERVICE:
        split.enterprise_support_spp += amount
    elif service_name in support_services:
        split.resold_support_spp += amount
