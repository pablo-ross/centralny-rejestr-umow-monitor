"""CSV storage of matched agreements (one file per filter) and JSON
state tracking (last successful run per filter, for incremental
dataZmianyOd queries)."""

import csv
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Set

logger = logging.getLogger(__name__)

CSV_FIELDS = [
    "idUmowy",
    "nazwa",
    "regon",
    "strony_nip",
    "dataZawarciaUmowy",
    "dataZakonczeniaUmowy",
    "dataPublikacji",
    "wartoscPrzedmiotuUmowy",
    "przedmiotUmowy",
    "statusUmowy",
    "first_seen_at",
]


class CsvStore:
    """Append-only CSV store for a single filter's matched agreements.

    The CSV itself is the source of truth for "already seen" records
    (deduplicated by idUmowy) -- no separate seen-ids tracker file.
    """

    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load_seen_ids(self) -> Set[str]:
        if not self.path.exists():
            return set()
        with self.path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            return {row["idUmowy"] for row in reader if row.get("idUmowy")}

    def append(self, records: List[Dict[str, Any]]) -> None:
        if not records:
            return
        file_exists = self.path.exists()
        with self.path.open("a", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
            if not file_exists:
                writer.writeheader()
            for record in records:
                writer.writerow({key: record.get(key, "") for key in CSV_FIELDS})
        logger.info("Appended %d record(s) to %s", len(records), self.path)

    @property
    def count(self) -> int:
        return len(self.load_seen_ids())


class StateStore:
    """Tracks the last successful run timestamp per filter, so the next
    run can query only agreements changed since then."""

    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._data: Dict[str, Any] = {}
        if self.path.exists():
            with self.path.open("r", encoding="utf-8") as fh:
                self._data = json.load(fh)

    def get_last_run(self, filter_name: str) -> str:
        return self._data.get(filter_name, {}).get("last_run", "")

    def set_last_run(self, filter_name: str, timestamp: str) -> None:
        self._data.setdefault(filter_name, {})["last_run"] = timestamp
        self._save()

    def _save(self) -> None:
        with self.path.open("w", encoding="utf-8") as fh:
            json.dump(self._data, fh, indent=2, ensure_ascii=False)
