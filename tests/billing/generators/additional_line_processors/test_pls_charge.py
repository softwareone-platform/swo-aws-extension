from decimal import Decimal

import pytest

from swo_aws_extension.billing.generators.additional_line_processors.pls_charge import (
    PlSChargeProcessor,
)
from swo_aws_extension.billing.models.invoice import (
    InvoiceEntity,
    OrganizationInvoice,
)
from swo_aws_extension.billing.models.journal_line import JournalDetails
from swo_aws_extension.billing.models.usage import (
    AccountUsage,
    OrganizationReport,
    OrganizationUsageResult,
    ServiceMetric,
)
from swo_aws_extension.constants import AWSRecordTypeEnum


def create_metric(service_name, record_type, amount, invoice_entity="Entity1"):
    return ServiceMetric(
        service_name=service_name,
        record_type=record_type,
        amount=Decimal(amount),
        invoice_entity=invoice_entity,
        invoice_id="INV-123",
        start_date="2025-10-01",
        end_date="2025-10-31",
    )


def create_enterprise_metric(account="ACC-1"):
    return create_metric("AWS Support (Enterprise)", AWSRecordTypeEnum.SUPPORT, "0.00")


def build_usage_result(metrics_by_account):
    return OrganizationUsageResult(
        reports=OrganizationReport(),
        usage_by_account={
            account_id: AccountUsage(metrics=metrics)
            for account_id, metrics in metrics_by_account.items()
        },
    )


def build_agreement(support_type="PartnerLedSupport", pls_charge_percentage=None):
    fulfillment = []
    if pls_charge_percentage is not None:
        fulfillment.append({"externalId": "plsChargePercentage", "value": pls_charge_percentage})
    return {
        "id": "AGR-1",
        "parameters": {
            "ordering": [
                {"externalId": "supportType", "value": support_type},
            ],
            "fulfillment": fulfillment,
        },
    }


@pytest.fixture
def organization_invoice():
    return OrganizationInvoice(
        principal_invoice_amount=Decimal("100.0"),
        entities={
            "Entity1": InvoiceEntity(
                invoice_id="INV-123",
                base_currency_code="USD",
                payment_currency_code="USD",
                exchange_rate=Decimal("1.0"),
            )
        },
    )


@pytest.fixture
def journal_details():
    return JournalDetails(
        agreement_id="AGR-1",
        mpa_id="MPA-1",
        start_date="2023-11-01",
        end_date="2023-11-30",
    )


def test_process_with_custom_percentage(journal_details, organization_invoice):
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("EC2", AWSRecordTypeEnum.USAGE, "200.00"),
            create_metric("RDS", AWSRecordTypeEnum.USAGE, "100.00"),
            create_enterprise_metric(),
        ],
    })
    manager = PlSChargeProcessor(Decimal("10.0"))

    result = manager.process(build_agreement(), usage_result, journal_details, organization_invoice)

    assert len(result) == 1
    assert result[0].price.unit_pp == Decimal("30.0")
    assert result[0].description.value1 == "SWO Enterprise support for AWS"
    assert result[0].external_ids.vendor == "MPA-1"


def test_process_with_default_percentage(journal_details, organization_invoice):
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("EC2", AWSRecordTypeEnum.USAGE, "100.00"),
            create_enterprise_metric(),
        ],
    })
    manager = PlSChargeProcessor(Decimal("5.0"))

    result = manager.process(build_agreement(), usage_result, journal_details, organization_invoice)

    assert len(result) == 1
    assert result[0].price.unit_pp == Decimal("5.0")


def test_process_sums_across_multiple_accounts(journal_details, organization_invoice):
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("EC2", AWSRecordTypeEnum.USAGE, "100.00"),
            create_enterprise_metric(),
        ],
        "ACC-2": [create_metric("RDS", AWSRecordTypeEnum.USAGE, "100.00")],
    })
    manager = PlSChargeProcessor(Decimal("10.0"))

    result = manager.process(build_agreement(), usage_result, journal_details, organization_invoice)

    assert len(result) == 1
    assert result[0].price.unit_pp == Decimal("20.0")


def test_process_returns_empty_when_zero_percentage(journal_details, organization_invoice):
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("EC2", AWSRecordTypeEnum.USAGE, "100.00"),
            create_enterprise_metric(),
        ],
    })
    manager = PlSChargeProcessor(Decimal("0.0"))

    result = manager.process(build_agreement(), usage_result, journal_details, organization_invoice)

    assert len(result) == 0


def test_process_returns_empty_when_no_usage(journal_details, organization_invoice):
    usage_result = build_usage_result({
        "ACC-1": [create_enterprise_metric()],
    })
    manager = PlSChargeProcessor(Decimal("5.0"))

    result = manager.process(build_agreement(), usage_result, journal_details, organization_invoice)

    assert len(result) == 0


def test_process_sums_usage_and_recurring_fees_net_of_bundled_discount(
    journal_details, organization_invoice
):
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("EC2", AWSRecordTypeEnum.USAGE, "100.00"),
            create_metric("Support", AWSRecordTypeEnum.SUPPORT, "50.00"),
            create_metric("EC2", AWSRecordTypeEnum.CREDIT, "-10.00"),
            create_metric("EC2", AWSRecordTypeEnum.SOLUTION_PROVIDER_PROGRAM_DISCOUNT, "-8.00"),
            create_metric("EC2", AWSRecordTypeEnum.RECURRING, "60.00"),
            create_metric("Savings Plans", AWSRecordTypeEnum.SAVING_PLAN_RECURRING_FEE, "40.00"),
            create_metric("CloudWatch", AWSRecordTypeEnum.BUNDLE_DISCOUNT, "-20.00"),
            create_enterprise_metric(),
        ],
    })
    manager = PlSChargeProcessor(Decimal("5.0"))

    result = manager.process(build_agreement(), usage_result, journal_details, organization_invoice)

    assert len(result) == 1
    assert result[0].price.unit_pp == Decimal("9.0")


def test_process_applies_exchange_rate(journal_details):
    invoice = OrganizationInvoice(
        principal_invoice_amount=Decimal("100.0"),
        entities={
            "AWS EMEA": InvoiceEntity(
                invoice_id="INV-001",
                base_currency_code="USD",
                payment_currency_code="EUR",
                exchange_rate=Decimal("0.90"),
            )
        },
    )
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("EC2", AWSRecordTypeEnum.USAGE, "100.00", "AWS EMEA"),
            create_enterprise_metric(),
        ],
    })
    manager = PlSChargeProcessor(Decimal("5.0"))

    result = manager.process(build_agreement(), usage_result, journal_details, invoice)

    assert len(result) == 1
    assert result[0].price.unit_pp == Decimal("4.5")


def test_process_returns_empty_when_invoice_amount_is_zero(journal_details, organization_invoice):
    organization_invoice.principal_invoice_amount = Decimal(0)
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("EC2", AWSRecordTypeEnum.USAGE, "100.00"),
            create_enterprise_metric(),
        ],
    })
    manager = PlSChargeProcessor(Decimal("5.0"))

    result = manager.process(build_agreement(), usage_result, journal_details, organization_invoice)

    assert len(result) == 0


def test_returns_empty_when_no_enterprise_support(journal_details, organization_invoice):
    usage_result = build_usage_result({
        "ACC-1": [create_metric("EC2", AWSRecordTypeEnum.USAGE, "200.00")],
    })
    manager = PlSChargeProcessor(Decimal("10.0"))

    result = manager.process(build_agreement(), usage_result, journal_details, organization_invoice)

    assert result == []


def test_returns_empty_when_support_type_is_resold(journal_details, organization_invoice):
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("EC2", AWSRecordTypeEnum.USAGE, "200.00"),
            create_enterprise_metric(),
        ],
    })
    manager = PlSChargeProcessor(Decimal("10.0"))

    result = manager.process(
        build_agreement(support_type="ResoldSupport"),
        usage_result,
        journal_details,
        organization_invoice,
    )

    assert result == []


@pytest.mark.parametrize(
    ("pls_charge_percentage", "expected_charge"),
    [
        ("8", Decimal("8.0")),
        ("7.5", Decimal("7.5")),
        ("5", Decimal("5.0")),
        ("", Decimal("5.0")),
        ("invalid", Decimal("5.0")),
        (None, Decimal("5.0")),
    ],
)
def test_process_uses_agreement_percentage(
    journal_details, organization_invoice, pls_charge_percentage, expected_charge
):
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("EC2", AWSRecordTypeEnum.USAGE, "100.00"),
            create_enterprise_metric(),
        ],
    })
    agreement = build_agreement(pls_charge_percentage=pls_charge_percentage)
    manager = PlSChargeProcessor(Decimal("5.0"))

    result = manager.process(agreement, usage_result, journal_details, organization_invoice)

    assert len(result) == 1
    assert result[0].price.unit_pp == expected_charge


def test_process_zero_agreement_percentage_generates_no_charge(
    journal_details, organization_invoice
):
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("EC2", AWSRecordTypeEnum.USAGE, "100.00"),
            create_enterprise_metric(),
        ],
    })
    manager = PlSChargeProcessor(Decimal("5.0"))

    result = manager.process(
        build_agreement(pls_charge_percentage="0"),
        usage_result,
        journal_details,
        organization_invoice,
    )

    assert result == []


@pytest.fixture
def split_journal_details():
    return JournalDetails(
        agreement_id="AGR-1",
        mpa_id="MPA-1",
        start_date="2023-11-01",
        end_date="2023-11-30",
        split_billing_enabled=True,
    )


def test_process_keeps_single_master_payer_line_without_split_billing(
    journal_details, organization_invoice
):
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("EC2", AWSRecordTypeEnum.USAGE, "300.00"),
            create_enterprise_metric(),
        ],
        "ACC-2": [create_metric("RDS", AWSRecordTypeEnum.USAGE, "100.00")],
    })
    manager = PlSChargeProcessor(Decimal("10.0"))

    result = manager.process(build_agreement(), usage_result, journal_details, organization_invoice)

    assert len(result) == 1
    assert result[0].price.unit_pp == Decimal("40.0")
    assert result[0].search.source.type == "Subscription"
    assert result[0].search.source.criteria_value == "MPA-1"


def test_process_splits_charge_by_linked_account_usage(split_journal_details, organization_invoice):
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("EC2", AWSRecordTypeEnum.USAGE, "300.00"),
            create_enterprise_metric(),
        ],
        "ACC-2": [create_metric("RDS", AWSRecordTypeEnum.USAGE, "100.00")],
        "ACC-3": [create_metric("Tool", AWSRecordTypeEnum.MARKETPLACE, "500.00")],
    })
    manager = PlSChargeProcessor(Decimal("10.0"))

    result = manager.process(
        build_agreement(), usage_result, split_journal_details, organization_invoice
    )

    amounts = {line.search.source.criteria_value: line.price.pp_x1 for line in result}
    assert amounts == {"ACC-1": Decimal("30.0"), "ACC-2": Decimal("10.0")}
    assert {line.search.source.type for line in result} == {"Subscription"}
    assert {line.description.value1 for line in result} == {"SWO Enterprise support for AWS"}
    assert result[0].description.value2.startswith("ACC-1/")


def test_process_split_assigns_rounding_residual_to_top_usage_account(
    split_journal_details, organization_invoice
):
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("EC2", AWSRecordTypeEnum.USAGE, "33.33"),
            create_enterprise_metric(),
        ],
        "ACC-2": [create_metric("RDS", AWSRecordTypeEnum.USAGE, "33.34")],
        "ACC-3": [create_metric("S3", AWSRecordTypeEnum.USAGE, "33.33")],
    })
    manager = PlSChargeProcessor(Decimal("10.0"))

    result = manager.process(
        build_agreement(), usage_result, split_journal_details, organization_invoice
    )

    amounts = {line.search.source.criteria_value: line.price.pp_x1 for line in result}
    assert amounts == {
        "ACC-1": Decimal("3.333000"),
        "ACC-2": Decimal("3.334000"),
        "ACC-3": Decimal("3.333000"),
    }
    assert sum(amounts.values()) == Decimal("10.0")
