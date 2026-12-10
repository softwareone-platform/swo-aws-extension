from swo_aws_extension.flows.steps.crm_tickets.templates.roles_removed import (
    ROLES_REMOVED_PLES_PARAGRAPH,
    ROLES_REMOVED_TEMPLATE,
)


def test_roles_removed_summary_with_ples_paragraph(roles_summary_values):
    summary_values = {**roles_summary_values, "ples_paragraph": ROLES_REMOVED_PLES_PARAGRAPH}

    result = ROLES_REMOVED_TEMPLATE.summary.format(**summary_values)

    assert ROLES_REMOVED_PLES_PARAGRAPH in result
    assert all(field_value in result for field_value in summary_values.values())
    assert "{" not in result


def test_roles_removed_summary_without_ples_paragraph(roles_summary_values):
    summary_values = {**roles_summary_values, "ples_paragraph": ""}

    result = ROLES_REMOVED_TEMPLATE.summary.format(**summary_values)

    assert ROLES_REMOVED_PLES_PARAGRAPH not in result
    assert "{" not in result
