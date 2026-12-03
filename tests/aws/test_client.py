import datetime as dt
from http import HTTPStatus

import boto3
import pytest
import requests
import responses
from botocore.exceptions import ClientError

from swo_aws_extension.aws.client import (
    MAX_RESULTS_PER_PAGE,
    get_linked_accounts_with_usage,
    get_paged_response,
)
from swo_aws_extension.aws.errors import (
    AWSError,
    IneligibleForBillingTransferError,
    TerminateResponsibilityTransferError,
)
from swo_aws_extension.models import BillingPeriod

OTHER_CONSTRAINT_REASON = "RESPONSIBILITY_TRANSFER_MAX_TRANSFERS_QUOTA_VIOLATION"


# InvalidInputException is the name given by AWS boto3 to the error we are testing:
# see more: https://boto3.amazonaws.com/v1/documentation/api/latest/reference/services/organizations/client/terminate_responsibility_transfer.html#
class InvalidInputException(ClientError):  # ruff:ignore[error-suffix-on-exception-name]
    """Dummy exception for testing purposes."""


class ResourceNotFoundException(ClientError):  # ruff:ignore[error-suffix-on-exception-name]
    """Dummy exception for testing purposes."""


# ConstraintViolationException is the name given by AWS boto3 to the error we are testing:
# see more: https://boto3.amazonaws.com/v1/documentation/api/latest/reference/services/organizations/client/invite_organization_to_transfer_responsibility.html
class ConstraintViolationException(ClientError):  # ruff:ignore[error-suffix-on-exception-name]
    """Dummy exception for testing purposes."""


@pytest.fixture
def constraint_violation_factory():
    def factory(message, reason=OTHER_CONSTRAINT_REASON):
        return ConstraintViolationException(
            {
                "Error": {"Code": "ConstraintViolationException", "Message": message},
                "Message": message,
                "Reason": reason,
                "ResponseMetadata": {"HTTPStatusCode": HTTPStatus.BAD_REQUEST},
            },
            "InviteOrganizationToTransferResponsibility",
        )

    return factory


@pytest.fixture
def resource_not_found_error():
    return ResourceNotFoundException(
        {"Error": {"Code": "ResourceNotFoundException"}},
        "GetInvoicePDF",
    )


@pytest.fixture
def mock_get_paged_response(mocker):
    return mocker.patch("swo_aws_extension.aws.client.get_paged_response", spec=True)


def test_instance_aws_client(config, aws_client_factory):
    result = aws_client_factory(config, "test_account_id", "test_role_name")

    assert result[0].credentials == {
        "AccessKeyId": "test_access_key",
        "SecretAccessKey": "test_secret_key",
        "SessionToken": "test_session_token",
    }


def test_instance_aws_client_empty_mpa_account_id(config, aws_client_factory):
    with pytest.raises(AWSError) as error:
        aws_client_factory(config, None, "test_role_name")

    assert "Parameter 'account_id' must be provided to assume the role." in str(error.value)


def test_get_inbound_transfers_success(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = [{"id": "transfer1"}, {"id": "transfer2"}]

    result = mock_aws_client.get_inbound_responsibility_transfers()

    assert result == [{"id": "transfer1"}, {"id": "transfer2"}]
    mock_get_paged_response.assert_called_once_with(
        mock_client.list_inbound_responsibility_transfers,
        "ResponsibilityTransfers",
        {"Type": "BILLING", "MaxResults": MAX_RESULTS_PER_PAGE},
    )


def test_get_inbound_transfers_empty(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = []

    result = mock_aws_client.get_inbound_responsibility_transfers()

    assert result == []
    mock_get_paged_response.assert_called_once_with(
        mock_client.list_inbound_responsibility_transfers,
        "ResponsibilityTransfers",
        {"Type": "BILLING", "MaxResults": MAX_RESULTS_PER_PAGE},
    )


def test_get_inbound_transfers_error(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.side_effect = AWSError("Some error occurred")

    with pytest.raises(AWSError, match="Some error occurred"):
        mock_aws_client.get_inbound_responsibility_transfers()

    mock_get_paged_response.assert_called_once_with(
        mock_client.list_inbound_responsibility_transfers,
        "ResponsibilityTransfers",
        {"Type": "BILLING", "MaxResults": MAX_RESULTS_PER_PAGE},
    )


def test_terminate_transfer_success(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    end_timestamp = dt.datetime(2025, 12, 31, tzinfo=dt.UTC)
    expected_response = {
        "ResponsibilityTransfer": {
            "Arn": "string",
            "Name": "string",
            "Id": "string",
            "Type": "BILLING",
            "Status": "WITHDRAWN",
            "Source": {"ManagementAccountId": "string", "ManagementAccountEmail": "string"},
            "Target": {"ManagementAccountId": "string", "ManagementAccountEmail": "string"},
            "StartTimestamp": dt.datetime(2024, 12, 31, tzinfo=dt.UTC),
            "EndTimestamp": end_timestamp,
            "ActiveHandshakeId": "string",
        }
    }
    mock_client.terminate_responsibility_transfer.return_value = expected_response

    result = mock_aws_client.terminate_responsibility_transfer("rt-8lr3q6sn", end_timestamp)

    assert result == expected_response
    mock_client.terminate_responsibility_transfer.assert_called_once_with(
        Id="rt-8lr3q6sn", EndTimestamp=end_timestamp
    )


def test_terminate_transfer_error(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    transfer_id = "rt-invalid"
    end_timestamp = dt.datetime(2025, 12, 31, 23, 59, 59, tzinfo=dt.UTC)
    mock_client.terminate_responsibility_transfer.side_effect = InvalidInputException(
        {
            "Error": {"Code": "InvalidInputException", "Message": "Invalid input"},
            "Reason": "SOME_REASON",
        },
        "TerminateResponsibilityTransfer",
    )

    with pytest.raises(TerminateResponsibilityTransferError) as error:
        mock_aws_client.terminate_responsibility_transfer(transfer_id, end_timestamp)

    assert (error.value.code, error.value.reason, error.value.message) == (
        "InvalidInputException",
        "SOME_REASON",
        "Invalid input",
    )


def test_terminate_transfer_error_without_reason(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    end_timestamp = dt.datetime(2025, 12, 31, 23, 59, 59, tzinfo=dt.UTC)
    mock_client.terminate_responsibility_transfer.side_effect = ClientError(
        {"Error": {"Code": "TooManyRequestsException", "Message": "Slow down"}},
        "TerminateResponsibilityTransfer",
    )

    with pytest.raises(TerminateResponsibilityTransferError) as error:
        mock_aws_client.terminate_responsibility_transfer("rt-transfer", end_timestamp)

    assert str(error.value) == "TooManyRequestsException (no reason): Slow down"


def test_delete_billing_group_success(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.list_billing_groups.return_value = {"BillingGroups": [{"Arn": "arn:bg"}]}

    result = mock_aws_client.delete_billing_group("arn:bg")

    assert result is True
    mock_client.list_billing_groups.assert_called_once_with(Filters={"Arns": ["arn:bg"]})
    mock_client.delete_billing_group.assert_called_once_with(Arn="arn:bg")


def test_delete_billing_group_missing(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.list_billing_groups.return_value = {"BillingGroups": []}

    result = mock_aws_client.delete_billing_group("arn:bg")

    assert result is False
    mock_client.delete_billing_group.assert_not_called()


def test_delete_billing_group_error(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.list_billing_groups.return_value = {"BillingGroups": [{"Arn": "arn:bg"}]}
    mock_client.delete_billing_group.side_effect = ClientError(
        {"Error": {"Code": "AccessDeniedException", "Message": "Denied"}},
        "DeleteBillingGroup",
    )

    with pytest.raises(AWSError, match="AccessDeniedException"):
        mock_aws_client.delete_billing_group("arn:bg")


def test_delete_relationship_success(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.exceptions.ResourceNotFoundException = ResourceNotFoundException

    result = mock_aws_client.delete_relationship_in_partner_central("pma-123456", "rel-123456")

    assert result is True
    mock_client.delete_relationship.assert_called_once_with(
        catalog="AWS",
        identifier="rel-123456",
        programManagementAccountIdentifier="pma-123456",
        clientToken="rel-123456",
    )


def test_delete_relationship_not_found(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.exceptions.ResourceNotFoundException = ResourceNotFoundException
    mock_client.delete_relationship.side_effect = ResourceNotFoundException(
        {"Error": {"Code": "ResourceNotFoundException", "Message": "Not found"}},
        "DeleteRelationship",
    )

    result = mock_aws_client.delete_relationship_in_partner_central("pma-123456", "rel-123456")

    assert result is False


def test_get_paged_response_success(mocker):
    method_mock = mocker.Mock()
    method_mock.side_effect = [
        {
            "ResponsibilityTransfers": [{"id": "transfer1"}, {"id": "transfer2"}],
            "NextToken": "token1",
        },
        {
            "ResponsibilityTransfers": [{"id": "transfer3"}],
        },
    ]

    result = get_paged_response(
        method_mock, "ResponsibilityTransfers", {"Type": "BILLING", "MaxResults": 2}
    )

    assert result == [
        {"id": "transfer1"},
        {"id": "transfer2"},
        {"id": "transfer3"},
    ]
    assert method_mock.call_args_list == [
        mocker.call(MaxResults=2, Type="BILLING"),
        mocker.call(MaxResults=2, NextToken="token1", Type="BILLING"),
    ]


def test_get_paged_response_custom_key(mocker):
    method_mock = mocker.Mock()
    method_mock.side_effect = [
        {
            "items": [{"id": "item1"}, {"id": "item2"}],
            "nextToken": "token1",
        },
        {
            "items": [{"id": "item3"}],
        },
    ]

    result = get_paged_response(
        method_mock, "items", {"catalog": "AWS"}, pagination_key="nextToken"
    )

    assert result == [{"id": "item1"}, {"id": "item2"}, {"id": "item3"}]
    assert method_mock.call_args_list == [
        mocker.call(catalog="AWS"),
        mocker.call(catalog="AWS", nextToken="token1"),
    ]


def test_get_paged_response_kwargs_none(mocker):
    method_mock = mocker.Mock(
        return_value={
            "ResponsibilityTransfers": [{"id": "transfer1"}],
        }
    )

    result = get_paged_response(method_mock, "ResponsibilityTransfers")

    assert result == [{"id": "transfer1"}]
    assert method_mock.call_args_list == [mocker.call()]


def test_get_paged_response_empty(mocker):
    method_mock = mocker.Mock(
        return_value={
            "ResponsibilityTransfers": [],
        }
    )

    result = get_paged_response(
        method_mock, "ResponsibilityTransfers", {"Type": "BILLING", "MaxResults": 20}
    )

    assert result == []
    assert method_mock.call_args_list == [mocker.call(MaxResults=20, Type="BILLING")]


def test_get_paged_response_single_page(mocker):
    method_mock = mocker.Mock(
        return_value={
            "ResponsibilityTransfers": [{"id": "transfer1"}, {"id": "transfer2"}],
        }
    )

    result = get_paged_response(
        method_mock, "ResponsibilityTransfers", {"Type": "BILLING", "MaxResults": 10}
    )

    assert result == [{"id": "transfer1"}, {"id": "transfer2"}]
    method_mock.assert_called_once_with(MaxResults=10, Type="BILLING")


def test_get_paged_response_empty_kwargs(mocker):
    method_mock = mocker.Mock(
        return_value={
            "ResponsibilityTransfers": [{"id": "transfer1"}],
        }
    )

    result = get_paged_response(method_mock, "ResponsibilityTransfers", {})

    assert result == [{"id": "transfer1"}]
    assert method_mock.call_args_list == [mocker.call()]


def test_invite_org_to_transfer_billing(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.invite_organization_to_transfer_responsibility.return_value = {
        "Handshake": {
            "Resources": [
                {"Type": "RESPONSIBILITY_TRANSFER", "Value": "RT-123"},
            ]
        }
    }

    result = mock_aws_client.invite_organization_to_transfer_billing(
        customer_id="test_account_id", start_timestamp=1767225600, source_name="test_source_name"
    )

    assert result == {
        "Handshake": {
            "Resources": [
                {"Type": "RESPONSIBILITY_TRANSFER", "Value": "RT-123"},
            ]
        }
    }
    mock_client.invite_organization_to_transfer_responsibility.assert_called_once_with(
        Type="BILLING",
        Target={"Id": "test_account_id", "Type": "ACCOUNT"},
        StartTimestamp=1767225600,
        SourceName="test_source_name",
    )


def test_invite_billing_transfer_ineligible_error(
    config, aws_client_factory, constraint_violation_factory
):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.exceptions.ConstraintViolationException = ConstraintViolationException
    ineligible_message = (
        "Ineligible for Billing Transfer. Your organization is subject to a pricing agreement"
        " with AWS that Billing Transfer does not support."
    )
    mock_client.invite_organization_to_transfer_responsibility.side_effect = (
        constraint_violation_factory(ineligible_message, "UNSUPPORTED_PRICING")
    )

    with pytest.raises(IneligibleForBillingTransferError) as error:
        mock_aws_client.invite_organization_to_transfer_billing(
            customer_id="test_account_id",
            start_timestamp=1767225600,
            source_name="test_source_name",
        )

    assert error.value.message == ineligible_message


def test_invite_billing_transfer_other_constraint(
    config, aws_client_factory, constraint_violation_factory
):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.exceptions.ConstraintViolationException = ConstraintViolationException
    mock_client.invite_organization_to_transfer_responsibility.side_effect = (
        constraint_violation_factory("Other constraint violation.")
    )

    with pytest.raises(AWSError) as error:
        mock_aws_client.invite_organization_to_transfer_billing(
            customer_id="test_account_id",
            start_timestamp=1767225600,
            source_name="test_source_name",
        )

    assert error.type is AWSError
    assert str(error.value) == (
        "AWS Client error. An error occurred (ConstraintViolationException) when calling the"
        " InviteOrganizationToTransferResponsibility operation: Other constraint violation."
        f' Details: {{"Reason": "{OTHER_CONSTRAINT_REASON}"}}'
    )


def test_invite_billing_transfer_other_reason(
    config, aws_client_factory, constraint_violation_factory
):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.exceptions.ConstraintViolationException = ConstraintViolationException
    mock_client.invite_organization_to_transfer_responsibility.side_effect = (
        constraint_violation_factory("Ineligible for Billing Transfer.")
    )

    with pytest.raises(AWSError) as error:
        mock_aws_client.invite_organization_to_transfer_billing(
            customer_id="test_account_id",
            start_timestamp=1767225600,
            source_name="test_source_name",
        )

    assert error.type is AWSError


def test_get_transfer_details(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.describe_responsibility_transfer.return_value = {
        "ResponsibilityTransfer": {
            "Id": "RT-123",
            "Status": "PENDING",
        }
    }

    result = mock_aws_client.get_responsibility_transfer_details(transfer_id="RT-123")

    assert result == {
        "ResponsibilityTransfer": {
            "Id": "RT-123",
            "Status": "PENDING",
        }
    }
    mock_client.describe_responsibility_transfer.assert_called_once_with(Id="RT-123")


def test_get_cost_and_usage_success(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, _ = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = [
        {"Groups": [{"Keys": ["123456789"], "Metrics": {"UnblendedCost": {"Amount": "100"}}}]}
    ]

    result = mock_aws_client.get_cost_and_usage(
        billing_period=BillingPeriod(start_date="2025-12-01", end_date="2025-12-31"),
    )

    assert result == [
        {"Groups": [{"Keys": ["123456789"], "Metrics": {"UnblendedCost": {"Amount": "100"}}}]}
    ]


def test_get_cost_and_usage_with_group(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, _ = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = [
        {"Groups": [{"Keys": ["123456789"], "Metrics": {"UnblendedCost": {"Amount": "100"}}}]}
    ]

    result = mock_aws_client.get_cost_and_usage(
        billing_period=BillingPeriod(start_date="2025-12-01", end_date="2025-12-31"),
        group_by=[{"Type": "DIMENSION", "Key": "LINKED_ACCOUNT"}],
    )

    assert result == [
        {"Groups": [{"Keys": ["123456789"], "Metrics": {"UnblendedCost": {"Amount": "100"}}}]}
    ]


def test_get_cost_and_usage_with_filter(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, _ = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = []

    result = mock_aws_client.get_cost_and_usage(
        billing_period=BillingPeriod(start_date="2025-12-01", end_date="2025-12-31"),
        filter_by={"Dimensions": {"Key": "SERVICE", "Values": ["Amazon EC2"]}},
    )

    assert result == []


def test_get_cost_and_usage_with_arn(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, _ = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = [
        {"Groups": [{"Keys": ["123456789"], "Metrics": {"UnblendedCost": {"Amount": "50"}}}]}
    ]

    result = mock_aws_client.get_cost_and_usage(
        billing_period=BillingPeriod(start_date="2025-12-01", end_date="2025-12-31"),
        view_arn="arn:aws:billing::123456789:billingview/test",
    )

    assert result == [
        {"Groups": [{"Keys": ["123456789"], "Metrics": {"UnblendedCost": {"Amount": "50"}}}]}
    ]


def test_get_cost_and_usage_empty(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, _ = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = []

    result = mock_aws_client.get_cost_and_usage(
        billing_period=BillingPeriod(start_date="2025-12-01", end_date="2025-12-31"),
    )

    assert result == []


def test_get_billing_view_success(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, _ = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = [
        {"arn": "arn:aws:billing::123456789:billingview/test", "name": "test-view"}
    ]

    result = mock_aws_client.get_current_billing_view_by_account_id(account_id="123456789")

    assert result == [{"arn": "arn:aws:billing::123456789:billingview/test", "name": "test-view"}]


def test_get_billing_view_empty(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, _ = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = []

    result = mock_aws_client.get_current_billing_view_by_account_id(account_id="123456789")

    assert result == []


def test_create_billing_group_success(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    expected_response = {"Arn": "arn:aws:billingconductor::123:billinggroup/test-billing-group"}
    mock_client.create_billing_group.return_value = expected_response

    result = mock_aws_client.create_billing_group(
        responsibility_transfer_arn="arn:aws:billing::123:responsibilitytransfer/RT-123",
        pricing_plan_arn="arn:aws:billingconductor::aws:pricingplan/BasicPricingPlan",
        name="billing-group-test",
        description="Billing group for MPA test_account_id",
    )

    assert result == expected_response
    mock_client.create_billing_group.assert_called_once_with(
        Name="billing-group-test",
        Description="Billing group for MPA test_account_id",
        ComputationPreference={
            "PricingPlanArn": "arn:aws:billingconductor::aws:pricingplan/BasicPricingPlan"
        },
        AccountGrouping={
            "ResponsibilityTransferArn": "arn:aws:billing::123:responsibilitytransfer/RT-123",
        },
    )


def test_create_billing_group_error(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.create_billing_group.side_effect = AWSError("Billing group creation failed")

    with pytest.raises(AWSError, match="Billing group creation failed"):
        mock_aws_client.create_billing_group(
            responsibility_transfer_arn="arn:aws:billing::123:responsibilitytransfer/RT-123",
            pricing_plan_arn="arn:aws:billingconductor::aws:pricingplan/BasicPricingPlan",
            name="billing-group-test",
            description="Billing group for MPA test_account_id",
        )

    mock_client.create_billing_group.assert_called_once()


def test_get_program_management_id_success(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.list_program_management_accounts.return_value = {"items": [{"id": "pma-123456"}]}

    result = mock_aws_client.get_program_management_id_by_account(account_id="123456789")

    assert result == "pma-123456"
    mock_client.list_program_management_accounts.assert_called_once_with(
        catalog="AWS", accountIds=["123456789"]
    )


def test_get_program_management_id_empty(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.list_program_management_accounts.return_value = {"items": []}

    result = mock_aws_client.get_program_management_id_by_account(account_id="123456789")

    assert not result
    mock_client.list_program_management_accounts.assert_called_once_with(
        catalog="AWS", accountIds=["123456789"]
    )


def test_get_program_management_id_error(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.list_program_management_accounts.side_effect = AWSError("API error")

    with pytest.raises(AWSError, match="API error"):
        mock_aws_client.get_program_management_id_by_account(account_id="123456789")

    mock_client.list_program_management_accounts.assert_called_once()


def test_create_relationship_success(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    expected_response = {"relationshipIdentifier": "rel-123456"}
    mock_client.create_relationship.return_value = expected_response

    result = mock_aws_client.create_relationship_in_partner_central(
        pma_identifier="pma-123456",
        mpa_id="123456789",
        scu="SCU-001",
    )

    assert result == expected_response
    mock_client.create_relationship.assert_called_once_with(
        catalog="AWS",
        associationType="END_CUSTOMER",
        programManagementAccountIdentifier="pma-123456",
        associatedAccountId="123456789",
        displayName="SCU-001-123456789",
        resaleAccountModel="END_CUSTOMER",
        sector="COMMERCIAL",
    )


def test_create_relationship_with_support_plan(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.create_relationship.return_value = {"relationshipDetail": {"id": "rel-123456"}}
    support_plan = {
        "partnerLedSupport": {
            "coverage": "ENTIRE_ORGANIZATION",
            "tamLocation": "sa-east-1",
        }
    }

    result = mock_aws_client.create_relationship_in_partner_central(
        pma_identifier="pma-123456",
        mpa_id="123456789",
        scu="SCU-001",
        requested_support_plan=support_plan,
    )

    assert result == {"relationshipDetail": {"id": "rel-123456"}}
    mock_client.create_relationship.assert_called_once_with(
        catalog="AWS",
        associationType="END_CUSTOMER",
        programManagementAccountIdentifier="pma-123456",
        associatedAccountId="123456789",
        displayName="SCU-001-123456789",
        resaleAccountModel="END_CUSTOMER",
        sector="COMMERCIAL",
        requestedSupportPlan=support_plan,
    )


def test_create_relationship_error(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.create_relationship.side_effect = AWSError("Relationship creation failed")

    with pytest.raises(AWSError, match="Relationship creation failed"):
        mock_aws_client.create_relationship_in_partner_central(
            pma_identifier="pma-123456",
            mpa_id="123456789",
            scu="SCU-001",
        )

    mock_client.create_relationship.assert_called_once()


def test_create_channel_handshake_success(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    expected_response = {"handshakeIdentifier": "hs-123456"}
    mock_client.create_channel_handshake.return_value = expected_response

    result = mock_aws_client.create_channel_handshake(
        pma_identifier="pma-123456",
        relationship_identifier="rel-123456",
        minimum_notice_days=60,
        note="Please accept your Service Terms contract with SoftwareOne",
    )

    assert result == expected_response
    mock_client.create_channel_handshake.assert_called_once_with(
        handshakeType="START_SERVICE_PERIOD",
        catalog="AWS",
        associatedResourceIdentifier="rel-123456",
        payload={
            "startServicePeriodPayload": {
                "programManagementAccountIdentifier": "pma-123456",
                "servicePeriodType": "MINIMUM_NOTICE_PERIOD",
                "minimumNoticeDays": "60",
                "note": "Please accept your Service Terms contract with SoftwareOne",
            }
        },
    )


def test_create_channel_handshake_error(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.create_channel_handshake.side_effect = AWSError("Handshake creation failed")

    with pytest.raises(AWSError, match="Handshake creation failed"):
        mock_aws_client.create_channel_handshake(
            pma_identifier="pma-123456",
            relationship_identifier="rel-123456",
            minimum_notice_days=60,
            note="Please accept your Service Terms contract with SoftwareOne",
        )

    mock_client.create_channel_handshake.assert_called_once()


def test_get_channel_handshakes_success(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = [
        {"handshakeIdentifier": "hs-1", "status": "ACCEPTED"},
        {"handshakeIdentifier": "hs-2", "status": "PENDING"},
    ]

    result = mock_aws_client.get_channel_handshakes_by_resource(resource_identifier="rel-123456")

    assert result == [
        {"handshakeIdentifier": "hs-1", "status": "ACCEPTED"},
        {"handshakeIdentifier": "hs-2", "status": "PENDING"},
    ]
    mock_get_paged_response.assert_called_once_with(
        mock_client.list_channel_handshakes,
        "items",
        {
            "catalog": "AWS",
            "participantType": "SENDER",
            "handshakeType": "START_SERVICE_PERIOD",
            "associatedResourceIdentifiers": ["rel-123456"],
            "maxResults": MAX_RESULTS_PER_PAGE,
        },
        pagination_key="nextToken",
    )


def test_get_channel_handshakes_empty(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = []

    result = mock_aws_client.get_channel_handshakes_by_resource(resource_identifier="rel-123456")

    assert result == []
    mock_get_paged_response.assert_called_once_with(
        mock_client.list_channel_handshakes,
        "items",
        {
            "catalog": "AWS",
            "participantType": "SENDER",
            "handshakeType": "START_SERVICE_PERIOD",
            "associatedResourceIdentifiers": ["rel-123456"],
            "maxResults": MAX_RESULTS_PER_PAGE,
        },
        pagination_key="nextToken",
    )


def test_get_channel_handshakes_error(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, _ = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.side_effect = AWSError("API error")

    with pytest.raises(AWSError, match="API error"):
        mock_aws_client.get_channel_handshakes_by_resource(resource_identifier="rel-123456")

    mock_get_paged_response.assert_called_once()


def test_get_channel_handshake_by_id_found(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, _ = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = [
        {"id": "hs-1", "status": "ACCEPTED"},
        {"id": "hs-2", "status": "PENDING"},
        {"id": "hs-3", "status": "REJECTED"},
    ]

    result = mock_aws_client.get_channel_handshake_by_id(
        resource_identifier="rel-123456", handshake_id="hs-2"
    )

    assert result == {"id": "hs-2", "status": "PENDING"}


def test_get_channel_handshake_by_id_not_found(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, _ = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = [
        {"id": "hs-1", "status": "ACCEPTED"},
        {"id": "hs-2", "status": "PENDING"},
    ]

    result = mock_aws_client.get_channel_handshake_by_id(
        resource_identifier="rel-123456", handshake_id="hs-999"
    )

    assert result is None


def test_get_channel_handshake_by_id_empty_list(
    config, aws_client_factory, mock_get_paged_response
):
    mock_aws_client, _ = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = []

    result = mock_aws_client.get_channel_handshake_by_id(
        resource_identifier="rel-123456", handshake_id="hs-1"
    )

    assert result is None


def test_list_invoice_summaries_success(config, aws_client_factory, mock_get_paged_response):
    mock_aws_client, _ = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_get_paged_response.return_value = [
        {
            "AccountId": "123456789",
            "InvoiceId": "INV-001",
            "InvoicingEntity": "AWS Inc.",
            "BillingPeriod": "2026-03",
            "InvoiceAmount": "100.00",
        }
    ]

    result = mock_aws_client.list_invoice_summaries_by_account_id("123456789", 2026, 3)

    assert len(result) == 1
    assert result[0]["InvoiceId"] == "INV-001"
    mock_get_paged_response.assert_called_once()


@pytest.mark.parametrize(
    "client_getter",
    [
        "_get_organization_client",
        "_get_sts_client",
        "_get_cost_explorer_client",
        "_get_billing_client",
        "_get_billing_conductor_client",
        "_get_partner_central_client",
        "_get_invoicing_client",
    ],
)
def test_boto3_clients_use_standard_retry_mode(config, aws_client_factory, client_getter):
    mock_aws_client, _ = aws_client_factory(config, "test_account_id", "test_role_name")

    getattr(mock_aws_client, client_getter)()  # act

    client_config = boto3.client.call_args.kwargs["config"]
    assert client_config.retries == {"mode": "standard"}


def test_assume_role_uses_standard_retry_mode(config, aws_client_factory):
    aws_client_factory(config, "test_account_id", "test_role_name")  # act

    assume_role_call = boto3.client.call_args_list[0]
    assert assume_role_call.kwargs["config"].retries == {"mode": "standard"}


def test_get_invoice_pdf_success(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    response = {"InvoicePDF": {"DocumentUrl": "https://example.test/invoice.pdf"}}
    mock_client.get_invoice_pdf.return_value = response

    result = mock_aws_client.get_invoice_pdf("INV-001")

    assert result == response
    mock_client.get_invoice_pdf.assert_called_once_with(InvoiceId="INV-001")


def test_get_invoice_pdf_retries_not_found(
    mocker, config, aws_client_factory, resource_not_found_error
):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.exceptions.ResourceNotFoundException = ResourceNotFoundException
    response = {"InvoicePDF": {"DocumentUrl": "https://example.test/invoice.pdf"}}
    mock_client.get_invoice_pdf.side_effect = [
        resource_not_found_error,
        resource_not_found_error,
        response,
    ]
    mock_sleep = mocker.patch("swo_aws_extension.aws.client.time.sleep", autospec=True)

    result = mock_aws_client.get_invoice_pdf("INV-001")

    assert result == response
    assert mock_client.get_invoice_pdf.call_count == 3
    assert mock_sleep.call_args_list == [mocker.call(1), mocker.call(2)]


@pytest.mark.parametrize(
    "error_code",
    ["AccessDeniedException", "ThrottlingException", "InternalServerException"],
)
def test_get_invoice_pdf_skips_other_errors(mocker, config, aws_client_factory, error_code):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.exceptions.ResourceNotFoundException = ResourceNotFoundException
    mock_client.get_invoice_pdf.side_effect = ClientError(
        {"Error": {"Code": error_code}},
        "GetInvoicePDF",
    )
    mock_sleep = mocker.patch("swo_aws_extension.aws.client.time.sleep", autospec=True)

    with pytest.raises(AWSError, match=error_code):
        mock_aws_client.get_invoice_pdf("INV-001")

    mock_client.get_invoice_pdf.assert_called_once_with(InvoiceId="INV-001")
    mock_sleep.assert_not_called()


def test_get_invoice_pdf_stops_after_three_tries(
    mocker, config, aws_client_factory, resource_not_found_error
):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.exceptions.ResourceNotFoundException = ResourceNotFoundException
    mock_client.get_invoice_pdf.side_effect = resource_not_found_error
    mock_sleep = mocker.patch("swo_aws_extension.aws.client.time.sleep", autospec=True)

    with pytest.raises(AWSError, match="ResourceNotFoundException"):
        mock_aws_client.get_invoice_pdf("INV-001")

    assert mock_client.get_invoice_pdf.call_count == 3
    assert mock_sleep.call_args_list == [mocker.call(1), mocker.call(2)]


def test_download_invoice_pdf_returns_content(config, aws_client_factory, requests_mocker):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    document_url = "https://example.test/invoice.pdf"
    mock_client.get_invoice_pdf.return_value = {"InvoicePDF": {"DocumentUrl": document_url}}
    requests_mocker.add(responses.GET, document_url, body=b"invoice-pdf", status=HTTPStatus.OK)

    result = mock_aws_client.download_invoice_pdf("INV-001")

    assert result == b"invoice-pdf"
    mock_client.get_invoice_pdf.assert_called_once_with(InvoiceId="INV-001")


def test_download_invoice_pdf_missing_url_raises(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.get_invoice_pdf.return_value = {"InvoicePDF": {}}

    with pytest.raises(AWSError, match="Invoice PDF URL is missing"):
        mock_aws_client.download_invoice_pdf("INV-001")


def test_download_invoice_pdf_unknown_status(config, aws_client_factory, requests_mocker):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    document_url = "https://example.test/invoice.pdf"
    mock_client.get_invoice_pdf.return_value = {"InvoicePDF": {"DocumentUrl": document_url}}
    requests_mocker.add(responses.GET, document_url, body=requests.ConnectionError("boom"))

    with pytest.raises(AWSError, match="HTTP status: unknown"):
        mock_aws_client.download_invoice_pdf("INV-001")


def test_download_invoice_pdf_error_redacts_url(config, aws_client_factory, requests_mocker):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    document_url = "https://example.test/invoice.pdf?X-Amz-Signature=super-secret-signature"
    mock_client.get_invoice_pdf.return_value = {"InvoicePDF": {"DocumentUrl": document_url}}
    requests_mocker.add(responses.GET, document_url, status=HTTPStatus.FORBIDDEN)

    with pytest.raises(AWSError) as exc_info:
        mock_aws_client.download_invoice_pdf("INV-001")

    assert "super-secret-signature" not in str(exc_info.value)
    assert "X-Amz-Signature" not in str(exc_info.value)
    assert "403 Forbidden" in str(exc_info.value)
    assert exc_info.value.__cause__ is None
    assert exc_info.value.__suppress_context__ is True


def test_get_linked_accounts_with_usage(mocker):
    billing_period = BillingPeriod(start_date="2025-12-01", end_date="2026-01-01")
    mock_aws = mocker.MagicMock()
    mock_aws.get_billing_views_by_account_id.return_value = [
        {"arn": "arn:aws:billing::123:billingview/v1"}
    ]
    mock_aws.get_cost_and_usage_with_attributes.return_value = (
        [{"Groups": [{"Keys": ["111111111111"]}, {"Keys": ["222222222222"]}]}],
        [
            {"Value": "111111111111", "Attributes": {"description": "Account One"}},
            {"Value": "222222222222", "Attributes": {"description": "Account Two"}},
        ],
    )

    result = get_linked_accounts_with_usage(mock_aws, "123456789012", billing_period, "AGR-001")

    assert result == [
        {"account_id": "111111111111", "account_name": "Account One"},
        {"account_id": "222222222222", "account_name": "Account Two"},
    ]
    mock_aws.get_billing_views_by_account_id.assert_called_once_with(
        "123456789012",
        start_date="2025-12-01",
        end_date="2025-12-31",
    )
    mock_aws.get_cost_and_usage_with_attributes.assert_called_once_with(
        billing_period=billing_period,
        view_arn="arn:aws:billing::123:billingview/v1",
        group_by=[{"Type": "DIMENSION", "Key": "LINKED_ACCOUNT"}],
    )


def test_get_linked_accounts_multiple_views(mocker):
    billing_period = BillingPeriod(start_date="2025-12-01", end_date="2026-01-01")
    mock_aws = mocker.MagicMock()
    mock_aws.get_billing_views_by_account_id.return_value = [
        {"arn": "arn:aws:billing::123:billingview/v1"},
        {"arn": "arn:aws:billing::123:billingview/v2"},
    ]
    mock_aws.get_cost_and_usage_with_attributes.side_effect = [
        (
            [{"Groups": [{"Keys": ["111111111111"]}]}],
            [{"Value": "111111111111", "Attributes": {"description": "Account One"}}],
        ),
        (
            [{"Groups": [{"Keys": ["222222222222"]}]}],
            [{"Value": "222222222222", "Attributes": {"description": "Account Two"}}],
        ),
    ]

    result = get_linked_accounts_with_usage(mock_aws, "123456789012", billing_period)

    assert result == [
        {"account_id": "111111111111", "account_name": "Account One"},
        {"account_id": "222222222222", "account_name": "Account Two"},
    ]
    assert mock_aws.get_cost_and_usage_with_attributes.call_count == 2


def test_get_linked_accounts_skips_error_view(mocker):
    billing_period = BillingPeriod(start_date="2025-12-01", end_date="2026-01-01")
    mock_aws = mocker.MagicMock()
    mock_aws.get_billing_views_by_account_id.return_value = [
        {"arn": "arn:aws:billing::123:billingview/v1"},
        {"arn": "arn:aws:billing::123:billingview/v2"},
    ]
    mock_aws.get_cost_and_usage_with_attributes.side_effect = [
        AWSError("Access denied"),
        (
            [{"Groups": [{"Keys": ["222222222222"]}]}],
            [{"Value": "222222222222", "Attributes": {"description": "Account Two"}}],
        ),
    ]

    result = get_linked_accounts_with_usage(mock_aws, "123456789012", billing_period, "AGR-001")

    assert result == [{"account_id": "222222222222", "account_name": "Account Two"}]
    assert mock_aws.get_cost_and_usage_with_attributes.call_count == 2


def test_get_linked_accounts_no_billing_views(mocker):
    billing_period = BillingPeriod(start_date="2025-12-01", end_date="2026-01-01")
    mock_aws = mocker.MagicMock()
    mock_aws.get_billing_views_by_account_id.return_value = []

    result = get_linked_accounts_with_usage(mock_aws, "123456789012", billing_period)

    assert result == []
    mock_aws.get_cost_and_usage_with_attributes.assert_not_called()


def test_cost_and_usage_with_attrs_single_page(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.get_cost_and_usage.return_value = {
        "ResultsByTime": [
            {"Groups": [{"Keys": ["111"], "Metrics": {"UnblendedCost": {"Amount": "10"}}}]}
        ],
        "DimensionValueAttributes": [
            {"Value": "111", "Attributes": {"description": "Account One"}},
        ],
    }
    billing_period = BillingPeriod(start_date="2025-12-01", end_date="2026-01-01")

    result = mock_aws_client.get_cost_and_usage_with_attributes(billing_period)

    assert result == (
        [{"Groups": [{"Keys": ["111"], "Metrics": {"UnblendedCost": {"Amount": "10"}}}]}],
        [{"Value": "111", "Attributes": {"description": "Account One"}}],
    )


def test_cost_and_usage_with_attrs_paginated(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.get_cost_and_usage.side_effect = [
        {
            "ResultsByTime": [
                {"Groups": [{"Keys": ["111"], "Metrics": {"UnblendedCost": {"Amount": "10"}}}]}
            ],
            "DimensionValueAttributes": [
                {"Value": "111", "Attributes": {"description": "Account One"}},
            ],
            "NextPageToken": "page2",
        },
        {
            "ResultsByTime": [
                {"Groups": [{"Keys": ["222"], "Metrics": {"UnblendedCost": {"Amount": "20"}}}]}
            ],
            "DimensionValueAttributes": [
                {"Value": "222", "Attributes": {"description": "Account Two"}},
            ],
        },
    ]
    billing_period = BillingPeriod(start_date="2025-12-01", end_date="2026-01-01")
    group_by = [{"Type": "DIMENSION", "Key": "LINKED_ACCOUNT"}]

    result = mock_aws_client.get_cost_and_usage_with_attributes(billing_period, group_by)

    assert len(result[0]) == 2
    assert len(result[1]) == 2
    assert mock_client.get_cost_and_usage.call_count == 2


def test_cost_and_usage_attrs_dedup(config, aws_client_factory):
    mock_aws_client, mock_client = aws_client_factory(config, "test_account_id", "test_role_name")
    mock_client.get_cost_and_usage.side_effect = [
        {
            "ResultsByTime": [{"Groups": []}],
            "DimensionValueAttributes": [
                {"Value": "111", "Attributes": {"description": "Account One"}},
            ],
            "NextPageToken": "page2",
        },
        {
            "ResultsByTime": [{"Groups": []}],
            "DimensionValueAttributes": [
                {"Value": "111", "Attributes": {"description": "Account One"}},
            ],
        },
    ]
    billing_period = BillingPeriod(start_date="2025-12-01", end_date="2026-01-01")

    result = mock_aws_client.get_cost_and_usage_with_attributes(billing_period)

    assert len(result[1]) == 1


def test_get_linked_accounts_dedup_across_views(mocker):
    billing_period = BillingPeriod(start_date="2025-12-01", end_date="2026-01-01")
    mock_aws = mocker.MagicMock()
    mock_aws.get_billing_views_by_account_id.return_value = [
        {"arn": "arn:aws:billing::123:billingview/v1"},
        {"arn": "arn:aws:billing::123:billingview/v2"},
    ]
    mock_aws.get_cost_and_usage_with_attributes.side_effect = [
        (
            [{"Groups": [{"Keys": ["111111111111"]}]}],
            [{"Value": "111111111111", "Attributes": {"description": "Account One"}}],
        ),
        (
            [{"Groups": [{"Keys": ["111111111111"]}, {"Keys": ["222222222222"]}]}],
            [
                {"Value": "111111111111", "Attributes": {"description": "Account One"}},
                {"Value": "222222222222", "Attributes": {"description": "Account Two"}},
            ],
        ),
    ]

    result = get_linked_accounts_with_usage(mock_aws, "123456789012", billing_period)

    assert result == [
        {"account_id": "111111111111", "account_name": "Account One"},
        {"account_id": "222222222222", "account_name": "Account Two"},
    ]
