from decimal import ROUND_DOWN, Decimal

from swo_aws_extension.billing.generators.currency import resolve_service_amount
from swo_aws_extension.billing.models.invoice import OrganizationInvoice
from swo_aws_extension.billing.models.usage import OrganizationUsageResult
from swo_aws_extension.constants import DEC_ZERO, AWSRecordTypeEnum

# Record types that make up the invoice usage: the base of the usage based service
# discount and of the PLS charge and discount. The Bundled Discount is negative, so
# the usage is always taken net of it. Flat rate subscriptions (Kiro) are billed as
# usage and carry SPP discount, so they count as usage too.
USAGE_RECORD_TYPES = frozenset((
    AWSRecordTypeEnum.USAGE,
    AWSRecordTypeEnum.RECURRING,
    AWSRecordTypeEnum.SAVING_PLAN_RECURRING_FEE,
    AWSRecordTypeEnum.BUNDLE_DISCOUNT,
    AWSRecordTypeEnum.FLAT_RATE_SUBSCRIPTION,
))

AMOUNT_DECIMALS = 6
_AMOUNT_QUANTUM = Decimal(1).scaleb(-AMOUNT_DECIMALS)


def calculate_account_totals_by_record_types(
    usage_result: OrganizationUsageResult,
    organization_invoice: OrganizationInvoice,
    record_types: set[str] | frozenset[str],
) -> dict[str, Decimal]:
    """Calculate the total service amount for specific record types per linked account."""
    totals: dict[str, Decimal] = {}
    for account_id, account_usage in usage_result.usage_by_account.items():
        totals[account_id] = sum(
            (
                resolve_service_amount(
                    metric.amount,
                    organization_invoice.entities.get(metric.invoice_entity or ""),
                )
                for metric in account_usage.metrics
                if metric.record_type in record_types
            ),
            DEC_ZERO,
        )
    return totals


def calculate_total_by_record_types(
    usage_result: OrganizationUsageResult,
    organization_invoice: OrganizationInvoice,
    record_types: set[str] | frozenset[str],
) -> Decimal:
    """Calculate the total service amount for specific record types across the organization."""
    account_totals = calculate_account_totals_by_record_types(
        usage_result, organization_invoice, record_types
    )
    return sum(account_totals.values(), DEC_ZERO)


def _truncated_shares(amount: Decimal, usage_by_account: dict[str, Decimal]) -> dict[str, Decimal]:
    total_usage = sum(usage_by_account.values(), DEC_ZERO)
    if total_usage == DEC_ZERO:
        return {}
    return {
        account_id: (amount * usage / total_usage).quantize(_AMOUNT_QUANTUM, rounding=ROUND_DOWN)
        for account_id, usage in usage_by_account.items()
        if usage != DEC_ZERO
    }


def split_amount_by_usage(
    amount: Decimal,
    usage_by_account: dict[str, Decimal],
) -> dict[str, Decimal]:
    """Split an amount across linked accounts proportionally to their usage.

    The shares always add up to the given amount. Each share is truncated, so the
    residual has the sign of the amount and cannot reverse a share when it is assigned
    to the account with the highest usage. Accounts without usage or left without a
    share are omitted, and nothing is returned when there is no usage to split by.
    """
    shares = _truncated_shares(amount, usage_by_account)
    if not shares:
        return {}

    top_account = max(shares, key=lambda account_id: (usage_by_account[account_id], account_id))
    shares[top_account] += amount - sum(shares.values(), DEC_ZERO)
    return {account_id: share for account_id, share in shares.items() if share != DEC_ZERO}
