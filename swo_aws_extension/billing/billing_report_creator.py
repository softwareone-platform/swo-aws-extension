import datetime as dt
from enum import StrEnum

from swo_aws_extension.billing.models.journal_result import (
    BillingReportRow,
    OrganizationSppSummaryRow,
)
from swo_aws_extension.billing.validation.report import VALIDATION_HEADERS, build_validation_rows
from swo_aws_extension.billing.validation.results import AgreementValidation
from swo_aws_extension.config import Config
from swo_aws_extension.logger import get_logger
from swo_aws_extension.swo.azure_blob_uploader import AzureBlobUploader
from swo_aws_extension.swo.excel_report_builder import CellValue, ExcelReportBuilder, Percent
from swo_aws_extension.swo.notifications.teams import Button, TeamsNotificationManager

logger = get_logger(__name__)

REPORT_FILE_PREFIX = "AWS-Billing-Report"
REPORT_TIMESTAMP_FORMAT = "%Y%m%d-%H%M%S"


class BillingReportHeader(StrEnum):
    """Column headers used across the billing report sheets."""

    AUTHORIZATION_ID = "Authorization ID"
    PMA = "PMA"
    AGREEMENT_ID = "Agreement ID"
    MPA = "MPA"
    LINKED_ACCOUNT = "Linked Account"
    SERVICE_NAME = "Service Name"
    PP = "PP"
    SP = "SP"
    CURRENCY = "Currency"
    INVOICE_ID = "Invoice ID"
    INVOICE_ENTITY = "Invoice Entity"
    EXCHANGE_RATE = "Exchange Rate"
    SPP_DISCOUNT = "SPP Discount"
    SPP_DISCOUNT_PCT = "SPP Discount %"
    LIST_PRICE = "List price"
    MARKUP = "Markup"


BILLING_REPORT_HEADERS = (
    BillingReportHeader.AUTHORIZATION_ID,
    BillingReportHeader.PMA,
    BillingReportHeader.AGREEMENT_ID,
    BillingReportHeader.MPA,
    BillingReportHeader.SERVICE_NAME,
    BillingReportHeader.PP,
    BillingReportHeader.SP,
    BillingReportHeader.CURRENCY,
    BillingReportHeader.INVOICE_ID,
    BillingReportHeader.INVOICE_ENTITY,
    BillingReportHeader.EXCHANGE_RATE,
    BillingReportHeader.SPP_DISCOUNT,
    BillingReportHeader.SPP_DISCOUNT_PCT,
)

BILLING_REPORT_BY_ACCOUNT_HEADERS = (
    BillingReportHeader.AUTHORIZATION_ID,
    BillingReportHeader.PMA,
    BillingReportHeader.AGREEMENT_ID,
    BillingReportHeader.MPA,
    BillingReportHeader.LINKED_ACCOUNT,
    BillingReportHeader.SERVICE_NAME,
    BillingReportHeader.PP,
    BillingReportHeader.SP,
    BillingReportHeader.CURRENCY,
    BillingReportHeader.INVOICE_ID,
    BillingReportHeader.INVOICE_ENTITY,
    BillingReportHeader.EXCHANGE_RATE,
    BillingReportHeader.SPP_DISCOUNT,
    BillingReportHeader.SPP_DISCOUNT_PCT,
)

SPP_SUMMARY_HEADERS = (
    BillingReportHeader.AUTHORIZATION_ID,
    BillingReportHeader.PMA,
    BillingReportHeader.AGREEMENT_ID,
    BillingReportHeader.MPA,
    BillingReportHeader.PP,
    BillingReportHeader.SP,
    BillingReportHeader.CURRENCY,
    BillingReportHeader.EXCHANGE_RATE,
    BillingReportHeader.SPP_DISCOUNT,
    BillingReportHeader.SPP_DISCOUNT_PCT,
    BillingReportHeader.LIST_PRICE,
    BillingReportHeader.MARKUP,
)


def _build_blob_name(folder: str, billing_period_str: str, scope: str = "") -> str:
    """Name the report by billing month, scope and the UTC generation time.

    The scope tells which authorizations a partial report covers and is left out of a
    full report. The timestamp keeps a rerun of the same month from overwriting the
    previous report.
    """
    generated_at = dt.datetime.now(dt.UTC).strftime(REPORT_TIMESTAMP_FORMAT)
    name_parts = (REPORT_FILE_PREFIX, billing_period_str, scope, generated_at)
    report_name = "_".join(part for part in name_parts if part)
    return f"{folder}{report_name}.xlsx"


class BillingReportCreator:
    """Creates a unified Excel billing report."""

    def __init__(
        self,
        config: Config,
        notifier: TeamsNotificationManager,
        scope: str = "",
    ) -> None:
        """Set up the report creator.

        ``scope`` is added to the file name of a report limited to some authorizations.
        """
        self._config = config
        self._notifier = notifier
        self._scope = scope
        self._excel_builder = ExcelReportBuilder(list(BILLING_REPORT_HEADERS))
        self._blob_uploader = AzureBlobUploader(
            connection_string=self._config.azure_storage_connection_string,
            container_name=self._config.azure_storage_container,
            sas_expiry_days=self._config.azure_storage_sas_expiry_days,
        )

    def create_and_notify_teams(
        self,
        billing_period_str: str,
        report_rows: list[BillingReportRow],
        rows_by_account: list[BillingReportRow] | None = None,
        spp_summary_rows: list[OrganizationSppSummaryRow] | None = None,
        validations: list[AgreementValidation] | None = None,
    ) -> None:
        """Create the report, upload to Azure, and notify teams."""
        if not report_rows:
            logger.info("No billing report rows. Skipping Excel report creation.")
            return

        logger.info("Creating billing report Excel file...")
        rows_data = self._build_rows_data(report_rows)
        excel_bytes = self._generate_excel(
            rows_data,
            self._build_rows_by_account_data(rows_by_account or []),
            self._build_spp_summary_rows_data(spp_summary_rows or []),
            build_validation_rows(validations or []),
        )
        blob_name = _build_blob_name(
            self._config.report_billing_folder, billing_period_str, self._scope
        )

        try:
            download_url = self._upload(excel_bytes, blob_name)
        except Exception as exc:
            logger.exception("Failed to upload billing report to Azure Blob Storage.")
            self._notifier.send_error(
                "Billing Report Failure",
                f"Failed to upload the monthly billing report to Azure: {exc}",
            )
            return

        self._notifier.send_success(
            "AWS Monthly Billing Report",
            (
                f"The billing report for **{billing_period_str}** has been generated "
                f"containing **{len(rows_data)}** rows."
            ),
            button=Button(label="Download report", url=download_url),
        )
        logger.info("Billing report uploaded and Teams notification sent.")

    def _generate_excel(
        self,
        rows_data: list[list[CellValue]],
        by_account_data: list[list[CellValue]],
        spp_summary_data: list[list[CellValue]],
        validation_data: list[list[CellValue]],
    ) -> bytes:
        return self._excel_builder.build_multi_sheet([
            ("Billing Report", list(BILLING_REPORT_HEADERS), rows_data),
            ("By Linked Account", list(BILLING_REPORT_BY_ACCOUNT_HEADERS), by_account_data),
            ("SPP Summary", list(SPP_SUMMARY_HEADERS), spp_summary_data),
            ("Validation", list(VALIDATION_HEADERS), validation_data),
        ])

    def _upload(self, excel_bytes: bytes, blob_name: str) -> str:
        return self._blob_uploader.upload_and_get_sas_url(excel_bytes, blob_name)

    def _build_rows_data(self, report_rows: list[BillingReportRow]) -> list[list[CellValue]]:
        return [
            [
                row.authorization_id,
                row.pma,
                row.agreement_id,
                row.mpa,
                row.service_name,
                float(row.pp),
                float(row.sp),
                row.currency,
                row.invoice_id,
                row.invoice_entity,
                float(row.exchange_rate),
                float(row.spp_discount),
                Percent(float(row.spp_discount_pct)),
            ]
            for row in report_rows
        ]

    def _build_rows_by_account_data(self, rows: list[BillingReportRow]) -> list[list[CellValue]]:
        return [
            [
                row.authorization_id,
                row.pma,
                row.agreement_id,
                row.mpa,
                row.linked_account,
                row.service_name,
                float(row.pp),
                float(row.sp),
                row.currency,
                row.invoice_id,
                row.invoice_entity,
                float(row.exchange_rate),
                float(row.spp_discount),
                Percent(float(row.spp_discount_pct)),
            ]
            for row in rows
        ]

    def _build_spp_summary_rows_data(
        self, rows: list[OrganizationSppSummaryRow]
    ) -> list[list[CellValue]]:
        return [
            [
                row.authorization_id,
                row.pma,
                row.agreement_id,
                row.mpa,
                float(row.pp),
                float(row.sp),
                row.currency,
                float(row.exchange_rate),
                float(row.spp_discount),
                Percent(float(row.spp_discount_pct)),
                float(row.list_price),
                Percent(float(row.markup)),
            ]
            for row in rows
        ]
