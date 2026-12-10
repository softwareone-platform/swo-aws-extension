from abc import ABC, abstractmethod
from decimal import Decimal

from swo_aws_extension.billing.generators.usage_utils import (
    AMOUNT_DECIMALS,
    USAGE_RECORD_TYPES,
    calculate_account_totals_by_record_types,
    split_amount_by_usage,
)
from swo_aws_extension.billing.models.invoice import OrganizationInvoice
from swo_aws_extension.billing.models.journal_line import (
    InvoiceDetails,
    JournalDetails,
    JournalLine,
)
from swo_aws_extension.billing.models.usage import OrganizationUsageResult
from swo_aws_extension.constants import DEC_ZERO, ItemSkuEnum
from swo_aws_extension.logger import get_logger

logger = get_logger(__name__)


class AdditionalLineProcessor(ABC):
    """Base for processors that add journal lines after the main per-account usage pass."""

    @abstractmethod
    def process(
        self,
        agreement: dict,
        usage_result: OrganizationUsageResult,
        journal_details: JournalDetails,
        organization_invoice: OrganizationInvoice,
    ) -> list[JournalLine]:
        """Return additional journal lines for the given agreement and usage data."""

    def _calculate_percentage_amount(self, base_amount: Decimal, percentage: Decimal) -> Decimal:
        return round(base_amount * (percentage / Decimal(100)), AMOUNT_DECIMALS)

    def _build_org_journal_lines(
        self,
        service_name: str,
        amount: Decimal,
        usage_result: OrganizationUsageResult,
        journal_details: JournalDetails,
        organization_invoice: OrganizationInvoice,
    ) -> list[JournalLine]:
        """Build the journal lines of a charge that belongs to the whole organization.

        With split billing the charge is split across the linked accounts by their usage
        share, one line per account. Otherwise, or when there is no usage to split by,
        the whole charge goes to the master payer account.
        """
        amount_by_account = self._split_by_linked_account(
            service_name, amount, usage_result, journal_details, organization_invoice
        ) or {journal_details.mpa_id: amount}
        return [
            self._build_org_journal_line(
                service_name, account_id, account_amount, journal_details, organization_invoice
            )
            for account_id, account_amount in amount_by_account.items()
            if account_amount != DEC_ZERO
        ]

    def _split_by_linked_account(
        self,
        service_name: str,
        amount: Decimal,
        usage_result: OrganizationUsageResult,
        journal_details: JournalDetails,
        organization_invoice: OrganizationInvoice,
    ) -> dict[str, Decimal]:
        if not journal_details.split_billing_enabled:
            return {}
        usage_by_account = calculate_account_totals_by_record_types(
            usage_result, organization_invoice, USAGE_RECORD_TYPES
        )
        amount_by_account = split_amount_by_usage(amount, usage_by_account)
        total_usage = sum(usage_by_account.values(), DEC_ZERO)
        for account_id, account_amount in amount_by_account.items():
            logger.info(
                "Distributing %s of '%s' to account %s (usage: %s / %s)",
                account_amount,
                service_name,
                account_id,
                usage_by_account[account_id],
                total_usage,
            )
        return amount_by_account

    def _build_org_journal_line(
        self,
        service_name: str,
        account_id: str,
        amount: Decimal,
        journal_details: JournalDetails,
        organization_invoice: OrganizationInvoice,
    ) -> JournalLine:
        invoice_details = InvoiceDetails(
            service_name=service_name,
            amount=amount,
            account_id=account_id,
            invoice_entity=organization_invoice.primary_entity_name,
            invoice_id=organization_invoice.primary_invoice_id,
            start_date=journal_details.start_date,
            end_date=journal_details.end_date,
        )
        return JournalLine.build(ItemSkuEnum.USAGE_SKU, journal_details, invoice_details)
