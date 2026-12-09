from decimal import Decimal

import pytest

from swo_aws_extension.billing.generators.journal_line import (
    JournalLineGenerator,
)
from swo_aws_extension.billing.generators.line_processors.credit import (
    CREDIT_PREFIX,
)
from swo_aws_extension.billing.generators.line_processors.spp_recovery import (
    SPP_PREFIX,
    SPP_SUFFIX,
    SPP_USAGE_COVERED_SUFFIX,
)
from swo_aws_extension.billing.models.invoice import OrganizationInvoice
from swo_aws_extension.billing.models.journal_line import JournalDetails
from swo_aws_extension.billing.models.usage import (
    AccountUsage,
    OrganizationReport,
    OrganizationUsageResult,
    ServiceMetric,
)
from swo_aws_extension.constants import AWSRecordTypeEnum


@pytest.fixture
def journal_details():
    return JournalDetails(
        agreement_id="AGR-123",
        mpa_id="MPA-456",
        start_date="2026-01-01",
        end_date="2026-01-31",
    )


@pytest.fixture
def generator():
    return JournalLineGenerator()


@pytest.fixture
def organization_invoice():
    return OrganizationInvoice()


def test_generate_single_metric(journal_details, generator, organization_invoice):
    metric = ServiceMetric(
        service_name="Amazon S3",
        record_type=AWSRecordTypeEnum.USAGE,
        amount=Decimal("100.50"),
        invoice_entity="AWS Inc.",
        start_date="2026-01-01",
        end_date="2026-01-31",
    )
    account_usage = AccountUsage(metrics=[metric])

    result = generator.generate("ACC-001", account_usage, journal_details, organization_invoice)

    assert len(result) == 1
    assert result[0].price.pp_x1 == Decimal("100.50")


def test_generate_multiple_metrics(journal_details, generator, organization_invoice):
    metrics = [
        ServiceMetric(
            service_name="Amazon S3",
            record_type=AWSRecordTypeEnum.USAGE,
            amount=Decimal("100.00"),
            invoice_entity="AWS Inc.",
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
        ServiceMetric(
            service_name="Amazon S3",
            record_type=AWSRecordTypeEnum.SUPPORT,
            amount=Decimal("10.00"),
            invoice_entity="AWS Inc.",
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
        ServiceMetric(
            service_name="Amazon EC2",
            record_type=AWSRecordTypeEnum.RECURRING,
            amount=Decimal("50.00"),
            invoice_entity="AWS Inc.",
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
    ]
    account_usage = AccountUsage(metrics=metrics)

    result = generator.generate("ACC-001", account_usage, journal_details, organization_invoice)

    assert len(result) == 3


@pytest.mark.parametrize(
    ("metrics", "expected_count"),
    [
        ([], 0),
        (
            [
                ServiceMetric(
                    service_name="Amazon S3",
                    record_type=AWSRecordTypeEnum.USAGE,
                    amount=Decimal(0),
                    start_date="2026-01-01",
                    end_date="2026-01-31",
                )
            ],
            0,
        ),
    ],
)
def test_generate_returns_empty_for_no_metrics(
    journal_details,
    generator,
    organization_invoice,
    metrics,
    expected_count,
):
    account_usage = AccountUsage(metrics=metrics)

    result = generator.generate("ACC-001", account_usage, journal_details, organization_invoice)

    assert len(result) == expected_count


def test_generate_excludes_non_billable_record_types(
    journal_details,
    generator,
    organization_invoice,
):
    metrics = [
        ServiceMetric(
            service_name="Amazon S3",
            record_type=AWSRecordTypeEnum.USAGE,
            amount=Decimal("100.00"),
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
        ServiceMetric(
            service_name="Amazon S3",
            record_type=AWSRecordTypeEnum.SOLUTION_PROVIDER_PROGRAM_DISCOUNT,
            amount=Decimal("-10.00"),
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
        ServiceMetric(
            service_name="Tax",
            record_type="Tax",
            amount=Decimal("10.00"),
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
    ]
    account_usage = AccountUsage(metrics=metrics)

    result = generator.generate("ACC-001", account_usage, journal_details, organization_invoice)

    assert len(result) == 1
    assert result[0].description.value1 == "Amazon S3"


def test_generate_includes_all_billable_record_types(
    journal_details,
    generator,
    organization_invoice,
):
    billable_types = [
        AWSRecordTypeEnum.USAGE,
        AWSRecordTypeEnum.SUPPORT,
        AWSRecordTypeEnum.RECURRING,
        AWSRecordTypeEnum.SAVING_PLAN_RECURRING_FEE,
        AWSRecordTypeEnum.CREDIT,
        "MARKETPLACE",
    ]
    metrics = [
        ServiceMetric(
            service_name="Amazon S3",
            record_type=record_type,
            amount=Decimal("10.00"),
            start_date="2026-01-01",
            end_date="2026-01-31",
        )
        for record_type in billable_types
    ]
    account_usage = AccountUsage(metrics=metrics)

    result = generator.generate("ACC-001", account_usage, journal_details, organization_invoice)

    assert len(result) == len(billable_types)


@pytest.mark.parametrize(
    ("invoice_id", "expected_invoice_id"),
    [
        ("INV-2026-001", "INV-2026-001"),
        ("", "invoice_id"),
    ],
)
def test_generate_handles_invoice_id(
    journal_details,
    generator,
    organization_invoice,
    invoice_id,
    expected_invoice_id,
):
    metric = ServiceMetric(
        service_name="Amazon S3",
        record_type=AWSRecordTypeEnum.USAGE,
        amount=Decimal("100.00"),
        invoice_id=invoice_id,
        start_date="2026-01-01",
        end_date="2026-01-31",
    )
    account_usage = AccountUsage(metrics=[metric])

    result = generator.generate("ACC-001", account_usage, journal_details, organization_invoice)

    assert result[0].external_ids.invoice == expected_invoice_id


def test_generate_includes_invoice_entity(journal_details, generator, organization_invoice):
    metric = ServiceMetric(
        service_name="Amazon S3",
        record_type=AWSRecordTypeEnum.USAGE,
        amount=Decimal("100.00"),
        invoice_entity="AWS Inc.",
        start_date="2026-01-01",
        end_date="2026-01-31",
    )
    account_usage = AccountUsage(metrics=[metric])

    result = generator.generate("ACC-001", account_usage, journal_details, organization_invoice)

    assert "AWS Inc." in result[0].description.value2


def test_generate_credit_metric_has_prefix(journal_details, generator, organization_invoice):
    metric = ServiceMetric(
        service_name="Amazon S3",
        record_type=AWSRecordTypeEnum.CREDIT,
        amount=Decimal("-50.00"),
        start_date="2026-01-01",
        end_date="2026-01-31",
    )
    account_usage = AccountUsage(metrics=[metric])

    result = generator.generate("ACC-001", account_usage, journal_details, organization_invoice)

    assert len(result) == 1
    assert result[0].description.value1 == f"{CREDIT_PREFIX}Amazon S3"


def test_generate_credit_processor_integration(journal_details, generator):
    metrics = [
        ServiceMetric(
            service_name="Amazon S3",
            record_type=AWSRecordTypeEnum.CREDIT,
            amount=Decimal("-50.00"),
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
        ServiceMetric(
            service_name="Amazon S3",
            record_type=AWSRecordTypeEnum.SOLUTION_PROVIDER_PROGRAM_DISCOUNT,
            amount=Decimal("-5.00"),
            invoice_entity="AWS Inc.",
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
    ]
    account_usage = AccountUsage(metrics=metrics)
    invoice = OrganizationInvoice(principal_invoice_amount=Decimal(0))

    result = generator.generate("ACC-001", account_usage, journal_details, invoice)

    assert len(result) == 2
    assert result[0].description.value1 == f"{CREDIT_PREFIX}Amazon S3"
    assert result[1].description.value1 == f"{SPP_PREFIX}Amazon S3{SPP_SUFFIX}"
    assert result[1].price.pp_x1 == Decimal("-5.00")


def test_generate_excludes_marketplace_tax(journal_details, generator, organization_invoice):
    metrics = [
        ServiceMetric(
            service_name="CloudGuard Network Security",
            record_type="MARKETPLACE",
            amount=Decimal("1310.40"),
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
        ServiceMetric(
            service_name="Tax",
            record_type="MARKETPLACE",
            amount=Decimal("248.98"),
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
    ]
    account_usage = AccountUsage(metrics=metrics)

    result = generator.generate("ACC-001", account_usage, journal_details, organization_invoice)

    assert len(result) == 1
    assert result[0].description.value1 == "CloudGuard Network Security"


def test_generate_excludes_support_when_pls_active(journal_details, organization_invoice):
    test_generator = JournalLineGenerator(is_pls=True)
    metrics = [
        ServiceMetric(
            service_name="Amazon S3",
            record_type=AWSRecordTypeEnum.USAGE,
            amount=Decimal("100.00"),
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
        ServiceMetric(
            service_name="AWS Support (Enterprise)",
            record_type=AWSRecordTypeEnum.SUPPORT,
            amount=Decimal("10.00"),
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
    ]
    account_usage = AccountUsage(metrics=metrics)

    result = test_generator.generate(
        "ACC-001", account_usage, journal_details, organization_invoice
    )

    assert len(result) == 1
    assert result[0].description.value1 == "Amazon S3"


def test_generate_returns_usage_spp_when_usage_covered_by_credits(journal_details):
    metrics = [
        ServiceMetric(
            service_name="Amazon S3",
            record_type=AWSRecordTypeEnum.USAGE,
            amount=Decimal("1000.00"),
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
        ServiceMetric(
            service_name="Amazon S3",
            record_type=AWSRecordTypeEnum.SOLUTION_PROVIDER_PROGRAM_DISCOUNT,
            amount=Decimal("-80.00"),
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
        ServiceMetric(
            service_name="AWS Data Transfer",
            record_type=AWSRecordTypeEnum.CREDIT,
            amount=Decimal("-920.00"),
            start_date="2026-01-01",
            end_date="2026-01-31",
        ),
    ]
    account_usage = AccountUsage(metrics=metrics)
    usage_result = OrganizationUsageResult(
        reports=OrganizationReport(),
        usage_by_account={"ACC-001": account_usage},
    )
    organization_invoice = OrganizationInvoice(principal_invoice_amount=Decimal("63.00"))
    test_generator = JournalLineGenerator(usage_result=usage_result)

    result = test_generator.generate(
        "ACC-001", account_usage, journal_details, organization_invoice
    )

    descriptions = [line.description.value1 for line in result]
    assert f"{SPP_PREFIX}Amazon S3{SPP_USAGE_COVERED_SUFFIX}" in descriptions
