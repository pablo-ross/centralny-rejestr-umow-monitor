"""Configuration loading for filters.yaml and config.ini."""

import configparser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from .schedule import ScheduleConfig


@dataclass
class FilterConfig:
    """A single named search: one or more criteria combined (AND within
    the filter), sent as-is into the CRU API's menuGlowne object."""

    name: str
    criteria: Dict[str, Any]
    label: str = ""
    enabled: bool = True

    def __post_init__(self):
        if not self.label:
            self.label = self.name
        if not self.criteria:
            raise ValueError(f"Filter '{self.name}' has no criteria")


def load_filters(path: str) -> List[FilterConfig]:
    """Load the list of filters from a YAML file.

    Expected shape:
        filters:
          - name: nip_example
            label: "Optional human label"
            criteria:
              nip: "1234567890"
            enabled: true  # optional, default true
    """
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Filters file not found: {path}")

    with file_path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}

    raw_filters = data.get("filters", [])
    if not raw_filters:
        raise ValueError(f"No filters defined in {path}")

    filters = []
    names_seen = set()
    for raw in raw_filters:
        name = raw["name"]
        if name in names_seen:
            raise ValueError(f"Duplicate filter name: {name}")
        names_seen.add(name)
        filters.append(
            FilterConfig(
                name=name,
                criteria=raw.get("criteria", {}),
                label=raw.get("label", ""),
                enabled=raw.get("enabled", True),
            )
        )
    return filters


@dataclass
class AppConfig:
    """Runtime configuration from config.ini."""

    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    interval_minutes: int = 30
    overlap_days: int = 2
    data_dir: str = "data"
    page_size: int = 50
    request_delay_seconds: float = 1.5
    schedule: ScheduleConfig = field(default_factory=ScheduleConfig)


def load_app_config(path: str) -> AppConfig:
    parser = configparser.ConfigParser()
    parser.read(path)

    telegram_bot_token = None
    telegram_chat_id = None
    if parser.has_section("telegram"):
        telegram_bot_token = parser.get("telegram", "bot_token", fallback=None)
        telegram_chat_id = parser.get("telegram", "chat_id", fallback=None)
        if telegram_bot_token in ("", "your-telegram-bot-token-here"):
            telegram_bot_token = None
        if telegram_chat_id in ("", "your-telegram-chat-id-here"):
            telegram_chat_id = None

    settings = {}
    if parser.has_section("settings"):
        settings = dict(parser.items("settings"))

    schedule = ScheduleConfig()
    if parser.has_section("schedule"):
        schedule = ScheduleConfig(
            enabled=parser.getboolean("schedule", "enabled", fallback=True),
            start_hour=parser.getint("schedule", "start_hour", fallback=8),
            end_hour=parser.getint("schedule", "end_hour", fallback=17),
            skip_weekends=parser.getboolean("schedule", "skip_weekends", fallback=True),
            skip_holidays=parser.getboolean("schedule", "skip_holidays", fallback=True),
            timezone=parser.get("schedule", "timezone", fallback="Europe/Warsaw"),
        )

    return AppConfig(
        telegram_bot_token=telegram_bot_token,
        telegram_chat_id=telegram_chat_id,
        interval_minutes=int(settings.get("interval_minutes", 30)),
        overlap_days=int(settings.get("overlap_days", 2)),
        data_dir=settings.get("data_dir", "data"),
        page_size=int(settings.get("page_size", 50)),
        request_delay_seconds=float(settings.get("request_delay_seconds", 1.5)),
        schedule=schedule,
    )
