import pytest

from cru_monitor.config import load_filters, load_app_config, FilterConfig


def test_load_filters_parses_criteria(tmp_path):
    yaml_path = tmp_path / "filters.yaml"
    yaml_path.write_text(
        """
filters:
  - name: nip_test
    label: "Test NIP"
    criteria:
      nip: "1234567890"
  - name: przedmiot_test
    criteria:
      przedmiotUmowy: "NIS2"
    enabled: false
"""
    )

    filters = load_filters(str(yaml_path))

    assert len(filters) == 2
    assert filters[0].name == "nip_test"
    assert filters[0].label == "Test NIP"
    assert filters[0].criteria == {"nip": "1234567890"}
    assert filters[0].enabled is True
    assert filters[1].label == "przedmiot_test"  # defaults to name
    assert filters[1].enabled is False


def test_load_filters_rejects_duplicate_names(tmp_path):
    yaml_path = tmp_path / "filters.yaml"
    yaml_path.write_text(
        """
filters:
  - name: dup
    criteria:
      nip: "1"
  - name: dup
    criteria:
      nip: "2"
"""
    )

    with pytest.raises(ValueError, match="Duplicate filter name"):
        load_filters(str(yaml_path))


def test_load_filters_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_filters(str(tmp_path / "missing.yaml"))


def test_filter_config_requires_criteria():
    with pytest.raises(ValueError, match="no criteria"):
        FilterConfig(name="empty", criteria={})


def test_load_app_config_defaults(tmp_path):
    ini_path = tmp_path / "config.ini"
    ini_path.write_text("")

    config = load_app_config(str(ini_path))

    assert config.telegram_bot_token is None
    assert config.telegram_chat_id is None
    assert config.interval_minutes == 30
    assert config.overlap_days == 2
    assert config.data_dir == "data"


def test_load_app_config_reads_telegram_and_settings(tmp_path):
    ini_path = tmp_path / "config.ini"
    ini_path.write_text(
        """
[telegram]
bot_token = abc123
chat_id = 999

[settings]
interval_minutes = 15
overlap_days = 5
data_dir = mydata
page_size = 25
"""
    )

    config = load_app_config(str(ini_path))

    assert config.telegram_bot_token == "abc123"
    assert config.telegram_chat_id == "999"
    assert config.interval_minutes == 15
    assert config.overlap_days == 5
    assert config.data_dir == "mydata"
    assert config.page_size == 25


def test_load_app_config_ignores_placeholder_telegram_values(tmp_path):
    ini_path = tmp_path / "config.ini"
    ini_path.write_text(
        """
[telegram]
bot_token = your-telegram-bot-token-here
chat_id = your-telegram-chat-id-here
"""
    )

    config = load_app_config(str(ini_path))

    assert config.telegram_bot_token is None
    assert config.telegram_chat_id is None
