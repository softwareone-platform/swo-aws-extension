from swo_aws_extension.swo.notifications.templates.roles_not_deployed import (
    ROLES_NOT_DEPLOYED_TEMPLATE,
)


def test_roles_not_deployed_body(roles_not_deployed_values):
    result = ROLES_NOT_DEPLOYED_TEMPLATE.body.format(**roles_not_deployed_values)

    assert all(field_value in result for field_value in roles_not_deployed_values.values())
    assert "{" not in result


def test_roles_not_deployed_subject():
    expected_subject = "Action required: AWS service roles not deployed"

    result = ROLES_NOT_DEPLOYED_TEMPLATE.subject

    assert result == expected_subject
