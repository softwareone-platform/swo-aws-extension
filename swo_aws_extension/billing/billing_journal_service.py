from collections import defaultdict
from collections.abc import Callable
from decimal import Decimal

from swo_aws_extension.billing.billing_invoice_attachment_creator import (
    BillingInvoiceAttachmentCreator,
)
from swo_aws_extension.billing.billing_report_creator import (
    BillingReportCreator,
)
from swo_aws_extension.billing.generators.authorization import (
    AuthorizationJournalGenerator,
)
from swo_aws_extension.billing.journal_manager import JournalManager
from swo_aws_extension.billing.models.context import BillingJournalContext
from swo_aws_extension.billing.models.journal_result import (
    AuthorizationJournalResult,
)
from swo_aws_extension.billing.providers import BillingAWSClientProvider
from swo_aws_extension.billing.validation.summary import describe_issues, describe_validation
from swo_aws_extension.config import Config
from swo_aws_extension.constants import (
    BILLING_INVOICE_ATTACHMENT_WARNING_TITLE,
    BILLING_JOURNAL_ERROR_TITLE,
    BILLING_VALIDATION_WARNING_TITLE,
)
from swo_aws_extension.logger import get_logger
from swo_aws_extension.swo.mpt.authorization import get_authorizations
from swo_aws_extension.swo.rql.query_builder import RQLQuery

logger = get_logger(__name__)


def _log_totals_by_mpa(authorization_id: str, generator_result: AuthorizationJournalResult) -> None:
    total_by_mpa: dict[str, Decimal] = defaultdict(Decimal)
    for line in generator_result.lines:
        total_by_mpa[line.external_ids.vendor] += line.price.pp_x1
    for mpa, total_amount in total_by_mpa.items():
        logger.info(
            "%s - [DRY-RUN] MPA %s total amount: %s",
            authorization_id,
            mpa,
            total_amount,
        )


def _log_dry_run_results(
    authorization_id: str, generator_result: AuthorizationJournalResult
) -> None:
    logger.info(
        "%s - [DRY-RUN] Generated %d journal lines for authorization %s",
        authorization_id,
        len(generator_result.lines),
        authorization_id,
    )
    logger.info("".join(entry.to_jsonl() for entry in generator_result.lines))
    _log_totals_by_mpa(authorization_id, generator_result)

    attachments = [
        f"{agr}.json"
        for agr, rep in generator_result.reports_by_agreement.items()
        if rep.organization_data or rep.accounts_data
    ]
    if attachments:
        logger.info("%s - [DRY-RUN] Attachments: %s", authorization_id, attachments)
    if generator_result.invoice_ids:
        logger.info(
            "%s - [DRY-RUN] Invoice IDs: %s",
            authorization_id,
            sorted(generator_result.invoice_ids),
        )
    for validation in generator_result.validations:
        logger.info(
            "%s - [DRY-RUN] Billing validation: %s",
            authorization_id,
            describe_validation(validation),
        )


def _notify_warnings(notifier, journal_results: list[AuthorizationJournalResult]) -> None:
    """Send the PLS mismatch and billing validation summaries, when there is something to say."""
    pls_mismatches = [
        mismatch for auth_result in journal_results for mismatch in auth_result.pls_mismatches
    ]
    if pls_mismatches:
        details = "\n\n".join(f"• {mismatch.description}" for mismatch in pls_mismatches)
        notifier.send_warning(
            title="PLS Mismatch Summary",
            text=f"{len(pls_mismatches)} agreement(s) with PLS mismatch:\n\n{details}",
        )
    validation_issues = describe_issues([
        validation for auth_result in journal_results for validation in auth_result.validations
    ])
    if validation_issues:
        notifier.send_warning(title=BILLING_VALIDATION_WARNING_TITLE, text=validation_issues)


def _seller_code(authorization: dict) -> str:
    owner = authorization.get("owner") or {}
    return owner.get("externalId") or authorization.get("id", "")


def _build_report_scope(authorizations: list[dict]) -> str:
    """Seller codes of the authorizations, to name a report limited to some of them.

    The authorization id is used when its owner has no external id.
    """
    seller_codes = [_seller_code(authorization) for authorization in authorizations]
    return "_".join(dict.fromkeys(code for code in seller_codes if code))


class BillingJournalService:
    """Generate billing journals for authorizations."""

    def __init__(
        self,
        job_context: BillingJournalContext,
        billing_aws_client_provider_factory: Callable[
            [Config, str], BillingAWSClientProvider
        ] = BillingAWSClientProvider,
    ) -> None:
        self._context = job_context
        self._mpt_client = job_context.mpt_client
        self._product_ids = job_context.product_ids
        self._authorizations = job_context.authorizations
        self._notifier = job_context.notifier
        self._generator = AuthorizationJournalGenerator(job_context)
        self._billing_aws_client_provider_factory = billing_aws_client_provider_factory

    def run(self) -> None:
        """Entry point for generating billing journals for all selected authorizations."""
        if self._context.dry_run:
            logger.info(
                "Starting execution in DRY-RUN mode. No journals will be created or uploaded."
            )

        logger.info("Generating billing journals for %s", self._context.billing_period)

        authorizations = get_authorizations(self._mpt_client, self._build_rql_query())
        if not authorizations:
            logger.info("No authorizations found")
            return

        journal_results = [
            auth_result
            for auth in authorizations
            if (auth_result := self._process_authorization(auth)) is not None
        ]

        # Only a run limited to some authorizations is tagged with them in the report name.
        report_scope = _build_report_scope(authorizations) if self._authorizations else ""
        self._generate_billing_report(journal_results, report_scope)
        _notify_warnings(self._notifier, journal_results)

    def _generate_billing_report(
        self, journal_results: list[AuthorizationJournalResult], report_scope: str
    ) -> None:
        report_rows = [
            row for auth_result in journal_results for row in auth_result.billing_report_rows
        ]
        report_rows_by_account = [
            row
            for auth_result in journal_results
            for row in auth_result.billing_report_rows_by_account
        ]
        spp_summary_rows = [
            row for auth_result in journal_results for row in auth_result.spp_summary_rows
        ]
        validations = [
            validation for auth_result in journal_results for validation in auth_result.validations
        ]
        if report_rows and not self._context.dry_run:
            report_creator = BillingReportCreator(
                self._context.config, self._context.notifier, report_scope
            )
            report_creator.create_and_notify_teams(
                self._context.billing_period.label,
                report_rows,
                report_rows_by_account,
                spp_summary_rows,
                validations,
            )

    def _process_authorization(self, authorization: dict) -> AuthorizationJournalResult | None:
        authorization_id = authorization.get("id", "")
        billing_aws_client_provider = self._billing_aws_client_provider_factory(
            self._context.config,
            authorization.get("externalIds", {}).get("operations", ""),
        )

        generator_result = self._generate_journal_lines(
            authorization,
            authorization_id,
            billing_aws_client_provider,
        )
        if not generator_result or not generator_result.lines:
            logger.info(
                "No journal lines generated for authorization %s",
                authorization_id,
            )
            return None

        logger.info(
            "Generated %d journal lines for authorization %s",
            len(generator_result.lines),
            authorization_id,
        )

        if self._context.dry_run:
            _log_dry_run_results(authorization_id, generator_result)
            return None

        journal_manager = JournalManager(self._context, authorization_id)

        journal = journal_manager.get_pending_journal()
        if not journal:
            journal = journal_manager.create_new_journal()
            logger.info("Created new journal: %s", journal.name)

        journal_manager.upload_journal(journal.id, generator_result.lines)
        if generator_result.reports_by_agreement:
            journal_manager.upload_attachments(
                journal.id,
                generator_result.reports_by_agreement,
            )
        self._create_invoice_attachments(
            journal.id,
            generator_result.invoice_ids,
            billing_aws_client_provider,
        )
        journal_manager.notify_success(journal.id, len(generator_result.lines))

        return generator_result

    def _generate_journal_lines(
        self,
        authorization: dict,
        authorization_id: str,
        billing_aws_client_provider: BillingAWSClientProvider,
    ) -> AuthorizationJournalResult | None:
        try:
            return self._generator.run(authorization, billing_aws_client_provider)
        except Exception:  # TODO: Catch specific exceptions and handle them accordingly
            logger.exception(
                "Failed to generate billing journals for authorization %s",
                authorization_id,
            )
            self._notifier.send_error(
                BILLING_JOURNAL_ERROR_TITLE,
                f"Failed to generate billing journals for authorization {authorization_id}",
            )
            return None

    def _create_invoice_attachments(
        self,
        journal_id: str,
        invoice_ids: set[str],
        billing_aws_client_provider: BillingAWSClientProvider,
    ) -> None:
        if not invoice_ids:
            return

        creator = BillingInvoiceAttachmentCreator(
            billing_aws_client_provider(),
            self._context.billing_api_client,
        )
        result = creator.create_for_journal(journal_id, invoice_ids)
        if result.failed_invoice_ids:
            failed_invoice_ids = ", ".join(sorted(result.failed_invoice_ids))
            self._notifier.send_warning(
                title=BILLING_INVOICE_ATTACHMENT_WARNING_TITLE,
                text=(
                    f"Failed to attach AWS invoices to journal {journal_id}: {failed_invoice_ids}"
                ),
            )

    def _build_rql_query(self) -> RQLQuery:
        rql_query = RQLQuery(product__id__in=self._product_ids)
        if self._authorizations:
            unique_ids = list(set(self._authorizations))
            rql_query = RQLQuery(id__in=unique_ids) & rql_query
        return rql_query
