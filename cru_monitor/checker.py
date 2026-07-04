"""Runs a single filter against the CRU API: fetch matches, verify them
client-side, diff against what's already stored, persist new rows."""

import itertools
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from .client import CRUClient
from .config import FilterConfig
from .storage import CsvStore, StateStore

logger = logging.getLogger(__name__)

DATE_FMT = "%d.%m.%Y"


def _polish_date_str(dt: datetime) -> str:
    return dt.strftime(DATE_FMT)


def _expand_criteria(criteria: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Expand a criteria dict where some values are lists (OR alternatives)
    into the cartesian product of single-valued criteria dicts.

    The CRU search API only supports AND within a single query, so an OR
    (e.g. przedmiotUmowy: ["a", "b"]) is implemented by running one query
    per alternative and merging the results.
    """
    keys = list(criteria.keys())
    value_lists = [
        value if isinstance(value, list) else [value] for value in criteria.values()
    ]
    return [dict(zip(keys, combo)) for combo in itertools.product(*value_lists)]


def _record_matches_criteria(record: Dict[str, Any], criteria: Dict[str, Any]) -> bool:
    """Client-side safety re-check.

    The CRU search endpoint is undocumented; we don't fully trust it to
    keep filtering exactly as expected. For text fields we can verify
    directly against the response (przedmiotUmowy, nazwa), we do a
    case-insensitive substring check. Fields not present on the list
    response (e.g. nip, regon are on regon but nip is not) can't be
    re-verified without an extra detail call, so they're trusted as-is.

    A list value means OR: the record matches the field if any of the
    alternatives is a substring match.
    """
    for key, value in criteria.items():
        if key in ("dataZmianyOd", "dataZmianyDo"):
            continue
        if key in record and isinstance(record.get(key), str):
            alternatives = value if isinstance(value, list) else [value]
            if not any(
                str(alt).casefold() in record[key].casefold() for alt in alternatives
            ):
                return False
    return True


def _extract_strony_nip(detail: Dict[str, Any]) -> str:
    strony = detail.get("stronyUmowy") or []
    parts = []
    for strona in strony:
        nip = strona.get("nip")
        nazwa = strona.get("nazwa") or f"{strona.get('imie', '')} {strona.get('nazwisko', '')}".strip()
        if nip:
            parts.append(f"{nazwa} ({nip})")
        elif nazwa:
            parts.append(nazwa)
    return "; ".join(parts)


class CruChecker:
    def __init__(
        self,
        client: CRUClient,
        data_dir: str,
        state_path: str,
        overlap_days: int = 2,
        page_size: int = 50,
        enrich_new_records: bool = True,
    ):
        self.client = client
        self.data_dir = data_dir
        self.state = StateStore(state_path)
        self.overlap_days = overlap_days
        self.page_size = page_size
        self.enrich_new_records = enrich_new_records

    def _store_for(self, filter_config: FilterConfig) -> CsvStore:
        return CsvStore(f"{self.data_dir}/{filter_config.name}.csv")

    def _build_criteria(self, filter_config: FilterConfig) -> Dict[str, Any]:
        criteria = dict(filter_config.criteria)
        last_run = self.state.get_last_run(filter_config.name)
        if last_run:
            last_run_dt = datetime.fromisoformat(last_run)
            window_start = last_run_dt - timedelta(days=self.overlap_days)
            criteria["dataZmianyOd"] = _polish_date_str(window_start)
        return criteria

    def check_filter(self, filter_config: FilterConfig) -> List[Dict[str, Any]]:
        """Run one filter, persist new matches, return them."""
        store = self._store_for(filter_config)
        seen_ids = store.load_seen_ids()
        criteria = self._build_criteria(filter_config)

        logger.info("Checking filter '%s' with criteria %s", filter_config.name, criteria)

        new_records = []
        now = datetime.now(timezone.utc)
        processed_ids = set()
        for criteria_variant in _expand_criteria(criteria):
            for record in self.client.search_all(criteria_variant, page_size=self.page_size):
                id_umowy = record.get("idUmowy")
                if not id_umowy or id_umowy in seen_ids or id_umowy in processed_ids:
                    continue
                processed_ids.add(id_umowy)
                if not _record_matches_criteria(record, filter_config.criteria):
                    logger.debug(
                        "Skipping %s: failed client-side re-check for filter '%s'",
                        id_umowy,
                        filter_config.name,
                    )
                    continue

                row = dict(record)
                row["first_seen_at"] = now.isoformat()

                if self.enrich_new_records:
                    try:
                        detail = self.client.get_agreement(id_umowy)
                        row["strony_nip"] = _extract_strony_nip(detail)
                        row["dataPublikacji"] = detail.get("dataPublikacji", "")
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Failed to fetch details for %s: %s", id_umowy, exc)

                new_records.append(row)
                seen_ids.add(id_umowy)

        store.append(new_records)
        self.state.set_last_run(filter_config.name, now.isoformat())

        if new_records:
            logger.info("Filter '%s': %d new agreement(s)", filter_config.name, len(new_records))
        else:
            logger.info("Filter '%s': no new agreements", filter_config.name)

        return new_records

    def check_all(self, filters: List[FilterConfig]) -> Dict[str, List[Dict[str, Any]]]:
        results = {}
        for filter_config in filters:
            if not filter_config.enabled:
                logger.debug("Skipping disabled filter '%s'", filter_config.name)
                continue
            try:
                results[filter_config.name] = self.check_filter(filter_config)
            except Exception as exc:  # noqa: BLE001
                logger.error("Error checking filter '%s': %s", filter_config.name, exc, exc_info=True)
                results[filter_config.name] = []
        return results
