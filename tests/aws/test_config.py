import os

import pytest

from swo_aws_extension.config import (
    DEFAULT_CRM_COB_TICKET_TITLE,
    DEFAULT_PLS_CHARGE_PERCENTAGE,
    Config,
    get_config,
)
from swo_aws_extension.constants import CRM_SERVICE_TYPE, CRM_SUB_SERVICE


def test_ccp_client_id(settings):
    settings.EXTENSION_CONFIG["CCP_CLIENT_ID"] = "test_client_id"

    result = get_config()

    assert result.ccp_client_id == "test_client_id"


def test_openid_scope(settings):
    settings.EXTENSION_CONFIG["AWS_OPENID_SCOPE"] = "test_scope"

    result = get_config()

    assert result.aws_openid_scope == "test_scope"


def test_ccp_oauth_url(settings):
    settings.EXTENSION_CONFIG["CCP_OAUTH_URL"] = "https://example.com/oauth2/token"

    result = get_config()

    assert result.ccp_oauth_url == "https://example.com/oauth2/token"


def test_ccp_scope(settings):
    settings.EXTENSION_CONFIG["CCP_SCOPE"] = "test_ccp_scope"

    result = get_config()

    assert result.ccp_scope == "test_ccp_scope"


def test_ccp_key_vault_secret_name(settings):
    settings.EXTENSION_CONFIG["CCP_KEY_VAULT_SECRET_NAME"] = "test_secret_name"

    result = get_config()

    assert result.ccp_key_vault_secret_name == "test_secret_name"


def test_get_file_contents_exists(tmp_path):
    path = tmp_path / "secret.txt"
    file_content = "super-secret"
    path.write_text(file_content, encoding="utf-8")

    result = Config()

    assert result.get_file_contents(str(path)) == file_content


def test_get_file_contents_not_exists(tmp_path):
    path = tmp_path / "nope.txt"
    cfg = Config()

    with pytest.raises(FileNotFoundError):
        cfg.get_file_contents(str(path))


def test_azure_env_password_already_set(monkeypatch, tmp_path):
    monkeypatch.setenv("AZURE_CLIENT_CERTIFICATE_PASSWORD", "already")
    monkeypatch.setenv("AZURE_CLIENT_PASSWORD_PATH", str(tmp_path / "whatever"))
    cfg = Config()

    cfg.setup_azure_env()  # act

    assert os.environ["AZURE_CLIENT_CERTIFICATE_PASSWORD"] == "already"


def test_azure_env_reads_file_if_path_set(monkeypatch, tmp_path):
    secret_file = tmp_path / "pwd.txt"
    secret_file.write_text("from-file", encoding="utf-8")
    monkeypatch.delenv("AZURE_CLIENT_CERTIFICATE_PASSWORD", raising=False)
    monkeypatch.setenv("AZURE_CLIENT_PASSWORD_PATH", str(secret_file))
    cfg = Config()

    cfg.setup_azure_env()  # act

    assert os.environ["AZURE_CLIENT_CERTIFICATE_PASSWORD"] == "from-file"


def test_init_triggers_setup(tmp_path, monkeypatch):
    # ensure __init__ picks up file path
    secret_file = tmp_path / "init.txt"
    secret_file.write_text("auto-set", encoding="utf-8")
    monkeypatch.delenv("AZURE_CLIENT_CERTIFICATE_PASSWORD", raising=False)
    monkeypatch.setenv("AZURE_CLIENT_PASSWORD_PATH", str(secret_file))

    Config()  # act

    assert os.environ["AZURE_CLIENT_CERTIFICATE_PASSWORD"] == "auto-set"


def test_billing_role_name(settings):
    settings.EXTENSION_CONFIG["BILLING_ROLE"] = "BillingRole"

    result = get_config()

    assert result.billing_role_name == "BillingRole"


def test_cco_manufacturer_code(settings):
    settings.EXTENSION_CONFIG["CCO_MANUFACTURER_CODE"] = "SWOTS"

    result = get_config()

    assert result.cco_manufacturer_code == "SWOTS"


def test_pls_charge_percentage(settings):
    settings.EXTENSION_CONFIG["PLS_CHARGE_PERCENTAGE"] = "5.0"

    result = get_config()

    assert result.pls_charge_percentage == DEFAULT_PLS_CHARGE_PERCENTAGE


def test_crm_cob_ticket_defaults(settings):
    cob_keys = {"CRM_COB_TICKET_TITLE", "CRM_COB_SERVICE_TYPE", "CRM_COB_SUB_SERVICE"}
    settings.EXTENSION_CONFIG = {
        key: config_value
        for key, config_value in settings.EXTENSION_CONFIG.items()
        if key not in cob_keys
    }

    result = get_config()

    assert (
        result.crm_cob_ticket_title,
        result.crm_cob_service_type,
        result.crm_cob_sub_service,
    ) == (DEFAULT_CRM_COB_TICKET_TITLE, CRM_SERVICE_TYPE, CRM_SUB_SERVICE)


def test_crm_cob_ticket_configured(settings):
    settings.EXTENSION_CONFIG = {
        **settings.EXTENSION_CONFIG,
        "CRM_COB_TICKET_TITLE": "COB title",
        "CRM_COB_SERVICE_TYPE": "COB type",
        "CRM_COB_SUB_SERVICE": "COB sub service",
    }

    result = get_config()

    assert (
        result.crm_cob_ticket_title,
        result.crm_cob_service_type,
        result.crm_cob_sub_service,
    ) == ("COB title", "COB type", "COB sub service")
