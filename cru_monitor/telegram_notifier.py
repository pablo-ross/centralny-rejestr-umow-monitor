"""Telegram notifications for newly matched CRU agreements."""

import logging
from typing import Any, Dict, List

import requests

logger = logging.getLogger(__name__)

# Temporary restriction: only notify for this contracting authority
# (Urząd Gminy Dopiewo), matched by NIP since "nazwa" casing/spelling
# varies across records (e.g. "URZĄD GMINY DOPIEWO"). Others are still
# stored in the CSV, just not pushed to Telegram.
NOTIFY_NIP_ALLOWLIST = {"7772006905"}


class TelegramNotifier:
    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.api_url = f"https://api.telegram.org/bot{bot_token}"

    def format_message(self, filter_label: str, records: List[Dict[str, Any]]) -> str:
        count = len(records)
        message = f"📄 *{filter_label}* — nowe umowy: {count}\n\n"

        for rec in records:
            message += f"*{rec.get('nazwa', '?')}*\n"
            przedmiot = rec.get("przedmiotUmowy", "")
            if przedmiot:
                message += f"  Przedmiot: {przedmiot}\n"
            wartosc = rec.get("wartoscPrzedmiotuUmowy", "")
            if wartosc != "":
                message += f"  Wartość: {wartosc} PLN\n"
            data = rec.get("dataZawarciaUmowy", "")
            if data:
                message += f"  Data zawarcia: {data}\n"
            strony = rec.get("strony_nip", "")
            if strony:
                message += f"  Strony: {strony}\n"
            message += "\n"

        return message.strip()

    def send_message(self, message: str) -> bool:
        try:
            url = f"{self.api_url}/sendMessage"
            payload = {
                "chat_id": self.chat_id,
                "text": message,
                "parse_mode": "Markdown",
            }
            response = requests.post(url, json=payload, timeout=10)
            response.raise_for_status()
            return True
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to send Telegram message: %s", exc)
            return False

    def notify_new_records(self, filter_label: str, records: List[Dict[str, Any]]) -> bool:
        records = [
            r
            for r in records
            if any(nip in r.get("strony_nip", "") for nip in NOTIFY_NIP_ALLOWLIST)
        ]
        if not records:
            return True
        message = self.format_message(filter_label, records)
        return self.send_message(message)

    def test_connection(self) -> bool:
        try:
            url = f"{self.api_url}/getMe"
            response = requests.get(url, timeout=10)
            response.raise_for_status()
            data = response.json()
            if data.get("ok"):
                username = data.get("result", {}).get("username", "unknown")
                logger.info("Telegram bot connected: @%s", username)
                return True
            logger.error("Failed to connect to Telegram: %s", data.get("description"))
            return False
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to connect to Telegram: %s", exc)
            return False
