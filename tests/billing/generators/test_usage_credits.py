from decimal import Decimal

import pytest

from swo_aws_extension.billing.generators.usage_credits import (
    calculate_usage_credits,
    get_support_service_names,
    is_support_service,
    is_usage_covered_by_credits,
)
from swo_aws_extension.billing.models.invoice import OrganizationInvoice
from swo_aws_extension.billing.models.usage import (
    AccountUsage,
    OrganizationReport,
    OrganizationUsageResult,
    ServiceMetric,
)
from swo_aws_extension.constants import AWSRecordTypeEnum

ENTERPRISE_SUPPORT = "AWS Support (Enterprise)"


def create_metric(service_name, record_type, amount):
    return ServiceMetric(
        service_name=service_name,
        record_type=record_type,
        amount=Decimal(amount),
        start_date="2026-01-01",
        end_date="2026-01-31",
    )


def build_usage_result(metrics_by_account):
    return OrganizationUsageResult(
        reports=OrganizationReport(),
        usage_by_account={
            account_id: AccountUsage(metrics=metrics)
            for account_id, metrics in metrics_by_account.items()
        },
    )


@pytest.fixture
def covered_metrics():
    """Usage wiped out by SPP discount plus credits; support and registrar still charged."""
    return [
        create_metric("Amazon S3", AWSRecordTypeEnum.USAGE, "1000.00"),
        create_metric("Amazon S3", AWSRecordTypeEnum.SOLUTION_PROVIDER_PROGRAM_DISCOUNT, "-80.00"),
        create_metric("AWS Data Transfer", AWSRecordTypeEnum.CREDIT, "-919.9996"),
        create_metric(ENTERPRISE_SUPPORT, AWSRecordTypeEnum.SUPPORT, "547.04"),
        create_metric(
            ENTERPRISE_SUPPORT, AWSRecordTypeEnum.SOLUTION_PROVIDER_PROGRAM_DISCOUNT, "-246.17"
        ),
        create_metric("Amazon Registrar", AWSRecordTypeEnum.OTHER, "63.00"),
    ]


def test_get_support_service_names():
    account_usage = AccountUsage(
        metrics=[
            create_metric("Amazon S3", AWSRecordTypeEnum.USAGE, "10.00"),
            create_metric(ENTERPRISE_SUPPORT, AWSRecordTypeEnum.SUPPORT, "5.00"),
        ]
    )

    result = get_support_service_names(account_usage)

    assert result == frozenset((ENTERPRISE_SUPPORT,))


def test_usage_covered_by_credits(covered_metrics):
    usage_result = build_usage_result({"ACC-1": covered_metrics})

    result = is_usage_covered_by_credits(usage_result)

    assert result is True


def test_usage_covered_by_credits_across_accounts():
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("Amazon S3", AWSRecordTypeEnum.USAGE, "1000.00"),
            create_metric(
                "Amazon S3", AWSRecordTypeEnum.SOLUTION_PROVIDER_PROGRAM_DISCOUNT, "-80.00"
            ),
        ],
        "ACC-2": [create_metric("AWS Data Transfer", AWSRecordTypeEnum.CREDIT, "-920.00")],
    })

    result = is_usage_covered_by_credits(usage_result)

    assert result is True


def test_usage_not_covered_when_credits_are_partial():
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("Amazon S3", AWSRecordTypeEnum.USAGE, "1000.00"),
            create_metric(
                "Amazon S3", AWSRecordTypeEnum.SOLUTION_PROVIDER_PROGRAM_DISCOUNT, "-80.00"
            ),
            create_metric("AWS Data Transfer", AWSRecordTypeEnum.CREDIT, "-500.00"),
        ]
    })

    result = is_usage_covered_by_credits(usage_result)

    assert result is False


def test_usage_not_covered_without_credits():
    usage_result = build_usage_result({
        "ACC-1": [create_metric("Amazon S3", AWSRecordTypeEnum.USAGE, "0.001")]
    })

    result = is_usage_covered_by_credits(usage_result)

    assert result is False


def test_usage_not_covered_when_credits_only_cover_support():
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("Amazon S3", AWSRecordTypeEnum.USAGE, "1000.00"),
            create_metric(
                "Amazon S3", AWSRecordTypeEnum.SOLUTION_PROVIDER_PROGRAM_DISCOUNT, "-80.00"
            ),
            create_metric(ENTERPRISE_SUPPORT, AWSRecordTypeEnum.SUPPORT, "920.00"),
            create_metric(ENTERPRISE_SUPPORT, AWSRecordTypeEnum.CREDIT, "-920.00"),
        ]
    })

    result = is_usage_covered_by_credits(usage_result)

    assert result is False


def test_calculate_usage_credits_leaves_support_credits_out(covered_metrics):
    covered_metrics.append(create_metric(ENTERPRISE_SUPPORT, AWSRecordTypeEnum.CREDIT, "-26.10"))
    usage_result = build_usage_result({"ACC-1": covered_metrics})

    result = calculate_usage_credits(usage_result, OrganizationInvoice())

    assert result == Decimal("-919.9996")


def test_calculate_usage_credits_without_credits():
    usage_result = build_usage_result({
        "ACC-1": [create_metric("Amazon S3", AWSRecordTypeEnum.USAGE, "10.00")]
    })

    result = calculate_usage_credits(usage_result, OrganizationInvoice())

    assert result == Decimal(0)


@pytest.mark.parametrize(
    ("service_name", "expected"),
    [
        (ENTERPRISE_SUPPORT, True),
        ("AWS Support (Business)", True),
        ("AWS Business Support+", True),
        ("Amazon S3", False),
        ("AWS Data Transfer", False),
    ],
)
def test_is_support_service(service_name, expected):
    result = is_support_service(service_name)

    assert result is expected


def test_get_support_service_names_without_support_charge():
    account_usage = AccountUsage(
        metrics=[
            create_metric("Amazon S3", AWSRecordTypeEnum.USAGE, "10.00"),
            create_metric(ENTERPRISE_SUPPORT, AWSRecordTypeEnum.CREDIT, "-5.00"),
        ]
    )

    result = get_support_service_names(account_usage)

    assert result == frozenset((ENTERPRISE_SUPPORT,))


def test_usage_not_covered_by_support_credit_without_support_charge():
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("Amazon S3", AWSRecordTypeEnum.USAGE, "1000.00"),
            create_metric(
                "Amazon S3", AWSRecordTypeEnum.SOLUTION_PROVIDER_PROGRAM_DISCOUNT, "-80.00"
            ),
            create_metric(ENTERPRISE_SUPPORT, AWSRecordTypeEnum.CREDIT, "-920.00"),
        ]
    })

    result = is_usage_covered_by_credits(usage_result)

    assert result is False


def test_calculate_usage_credits_leaves_support_credit_without_support_charge_out():
    usage_result = build_usage_result({
        "ACC-1": [
            create_metric("Amazon S3", AWSRecordTypeEnum.USAGE, "1000.00"),
            create_metric("Amazon S3", AWSRecordTypeEnum.CREDIT, "-100.00"),
            create_metric(ENTERPRISE_SUPPORT, AWSRecordTypeEnum.CREDIT, "-920.00"),
        ]
    })

    result = calculate_usage_credits(usage_result, OrganizationInvoice())

    assert result == Decimal("-100.00")
