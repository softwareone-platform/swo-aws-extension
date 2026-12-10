from decimal import Decimal

from swo_aws_extension.billing.generators.currency import resolve_service_amount
from swo_aws_extension.billing.generators.usage_utils import USAGE_RECORD_TYPES
from swo_aws_extension.billing.models.invoice import OrganizationInvoice
from swo_aws_extension.billing.models.usage import AccountUsage, OrganizationUsageResult
from swo_aws_extension.constants import DEC_ZERO, AWSRecordTypeEnum

# Cost Explorer amounts carry many decimals, so a usage fully covered by credits nets
# to a few ten-thousandths instead of an exact zero. Base currency.
CREDIT_COVERAGE_TOLERANCE = Decimal("0.01")

_CREDIT_RECORD_TYPES = frozenset((AWSRecordTypeEnum.CREDIT,))
_SPP_RECORD_TYPES = frozenset((AWSRecordTypeEnum.SOLUTION_PROVIDER_PROGRAM_DISCOUNT,))


def is_support_service(service_name: str) -> bool:
    """Whether the service name is an AWS Support plan, whatever its record type."""
    return service_name.startswith("AWS") and "Support" in service_name


def get_support_service_names(account_usage: AccountUsage) -> frozenset[str]:
    """Names of the AWS Support services in the account.

    A service is support when it is billed with the ``Support`` record type or when it
    is named as an AWS Support plan, so a credit or an SPP discount on support is still
    recognised in a period without the support charge.
    """
    return frozenset(
        metric.service_name
        for metric in account_usage.metrics
        if metric.record_type == AWSRecordTypeEnum.SUPPORT
        or is_support_service(metric.service_name)
    )


def _base_currency_total(
    usage_result: OrganizationUsageResult,
    record_types: frozenset[str],
    *,
    skip_support_services: bool = False,
) -> Decimal:
    total = DEC_ZERO
    for account_usage in usage_result.usage_by_account.values():
        skipped_services = (
            get_support_service_names(account_usage) if skip_support_services else frozenset()
        )
        total += sum(
            (
                metric.amount
                for metric in account_usage.metrics
                if metric.record_type in record_types
                and metric.service_name not in skipped_services
            ),
            DEC_ZERO,
        )
    return total


def is_usage_covered_by_credits(usage_result: OrganizationUsageResult) -> bool:
    """Whether the credits cover the whole usage of the organization.

    AWS applies the SPP discount before the credits, so a usage fully covered by
    credits nets to zero: usage + SPP discount on usage + credits. Support and its
    SPP discount and credits are left out, as are the charges that are not usage
    (Marketplace, tax, fees), so the invoice can still be above zero.
    """
    usage_total = _base_currency_total(usage_result, USAGE_RECORD_TYPES)
    credits_total = _base_currency_total(
        usage_result, _CREDIT_RECORD_TYPES, skip_support_services=True
    )
    spp_total = _base_currency_total(usage_result, _SPP_RECORD_TYPES, skip_support_services=True)
    if DEC_ZERO in {credits_total, spp_total}:
        return False
    return abs(usage_total + credits_total + spp_total) <= CREDIT_COVERAGE_TOLERANCE


def calculate_usage_credits(
    usage_result: OrganizationUsageResult,
    organization_invoice: OrganizationInvoice,
) -> Decimal:
    """Total of the credits applied to usage across the organization, zero or negative.

    Credits applied to support services are left out: they do not reduce the usage.
    """
    total = DEC_ZERO
    for account_usage in usage_result.usage_by_account.values():
        support_services = get_support_service_names(account_usage)
        total += sum(
            (
                resolve_service_amount(
                    metric.amount,
                    organization_invoice.entities.get(metric.invoice_entity or ""),
                )
                for metric in account_usage.get_metrics_by_record_type(AWSRecordTypeEnum.CREDIT)
                if metric.service_name not in support_services
            ),
            DEC_ZERO,
        )
    return total
