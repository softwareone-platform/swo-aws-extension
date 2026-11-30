from decimal import Decimal

import pytest

from swo_aws_extension.billing.generators.usage_utils import (
    USAGE_RECORD_TYPES,
    calculate_account_totals_by_record_types,
    calculate_total_by_record_types,
    split_amount_by_usage,
)
from swo_aws_extension.billing.models.invoice import InvoiceEntity, OrganizationInvoice
from swo_aws_extension.billing.models.usage import (
    AccountUsage,
    OrganizationReport,
    OrganizationUsageResult,
    ServiceMetric,
)
from swo_aws_extension.constants import AWSRecordTypeEnum


def create_metric(record_type, amount, invoice_entity="Entity1"):
    return ServiceMetric(
        service_name="Service",
        record_type=record_type,
        amount=Decimal(amount),
        invoice_entity=invoice_entity,
        start_date="2025-10-01",
        end_date="2025-10-31",
    )


@pytest.fixture
def organization_invoice():
    return OrganizationInvoice(
        entities={
            "Entity1": InvoiceEntity(
                invoice_id="INV-1",
                base_currency_code="USD",
                payment_currency_code="USD",
                exchange_rate=Decimal("1.0"),
            ),
            "EntityEUR": InvoiceEntity(
                invoice_id="INV-2",
                base_currency_code="USD",
                payment_currency_code="EUR",
                exchange_rate=Decimal("0.5"),
            ),
        },
    )


@pytest.fixture
def usage_result():
    return OrganizationUsageResult(
        reports=OrganizationReport(),
        usage_by_account={
            "ACC-1": AccountUsage(
                metrics=[
                    create_metric(AWSRecordTypeEnum.USAGE, "100.00"),
                    create_metric(AWSRecordTypeEnum.RECURRING, "20.00"),
                    create_metric(AWSRecordTypeEnum.BUNDLE_DISCOUNT, "-10.00"),
                    create_metric(AWSRecordTypeEnum.CREDIT, "-50.00"),
                    create_metric(AWSRecordTypeEnum.SUPPORT, "30.00"),
                ]
            ),
            "ACC-2": AccountUsage(
                metrics=[create_metric(AWSRecordTypeEnum.USAGE, "40.00", "EntityEUR")]
            ),
            "ACC-3": AccountUsage(metrics=[create_metric(AWSRecordTypeEnum.MARKETPLACE, "70.00")]),
        },
    )


def test_calculate_account_totals_by_record_types(usage_result, organization_invoice):
    result = calculate_account_totals_by_record_types(
        usage_result, organization_invoice, USAGE_RECORD_TYPES
    )

    assert result == {
        "ACC-1": Decimal("110.00"),
        "ACC-2": Decimal("20.00"),
        "ACC-3": Decimal(0),
    }


def test_calculate_total_by_record_types(usage_result, organization_invoice):
    result = calculate_total_by_record_types(usage_result, organization_invoice, USAGE_RECORD_TYPES)

    assert result == Decimal("130.00")


def test_split_amount_by_usage_proportionally():
    usage_by_account = {
        "ACC-1": Decimal("300.00"),
        "ACC-2": Decimal("100.00"),
        "ACC-3": Decimal("0.00"),
    }

    result = split_amount_by_usage(Decimal("-40.00"), usage_by_account)

    assert result == {"ACC-1": Decimal("-30.00"), "ACC-2": Decimal("-10.00")}


def test_split_amount_by_usage_assigns_residual_to_top_usage_account():
    usage_by_account = {
        "ACC-1": Decimal("1.00"),
        "ACC-2": Decimal("2.00"),
        "ACC-3": Decimal("1.00"),
    }

    result = split_amount_by_usage(Decimal("100.000001"), usage_by_account)

    assert result == {
        "ACC-1": Decimal("25.000000"),
        "ACC-2": Decimal("50.000001"),
        "ACC-3": Decimal("25.000000"),
    }
    assert sum(result.values()) == Decimal("100.000001")


def test_split_amount_by_usage_breaks_ties_deterministically():
    usage_by_account = {
        "ACC-2": Decimal("1.00"),
        "ACC-1": Decimal("1.00"),
        "ACC-3": Decimal("1.00"),
    }

    result = split_amount_by_usage(Decimal("10.00"), usage_by_account)

    assert result == {
        "ACC-1": Decimal("3.333333"),
        "ACC-2": Decimal("3.333333"),
        "ACC-3": Decimal("3.333334"),
    }


def test_split_amount_by_usage_residual_never_reverses_the_sign_of_a_share():
    usage_by_account = {
        "ACC-1": Decimal("1.00"),
        "ACC-2": Decimal("1.00"),
        "ACC-3": Decimal("1.00"),
        "ACC-4": Decimal("1.00"),
        "ACC-5": Decimal("1.00"),
    }

    result = split_amount_by_usage(Decimal("0.000008"), usage_by_account)

    assert result == {
        "ACC-1": Decimal("0.000001"),
        "ACC-2": Decimal("0.000001"),
        "ACC-3": Decimal("0.000001"),
        "ACC-4": Decimal("0.000001"),
        "ACC-5": Decimal("0.000004"),
    }


def test_split_amount_by_usage_omits_accounts_left_without_share():
    usage_by_account = {"ACC-1": Decimal("1.00"), "ACC-2": Decimal("1.00")}

    result = split_amount_by_usage(Decimal("-0.000001"), usage_by_account)

    assert result == {"ACC-2": Decimal("-0.000001")}


def test_split_amount_by_usage_returns_empty_without_usage():
    result = split_amount_by_usage(Decimal("10.00"), {"ACC-1": Decimal(0)})

    assert result == {}
