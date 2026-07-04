from cru_monitor.storage import CsvStore, StateStore


def test_csv_store_load_seen_ids_empty_when_no_file(tmp_path):
    store = CsvStore(str(tmp_path / "sub" / "filter.csv"))
    assert store.load_seen_ids() == set()


def test_csv_store_append_and_reload(tmp_path):
    store = CsvStore(str(tmp_path / "filter.csv"))
    records = [
        {"idUmowy": "id1", "nazwa": "Firma A", "przedmiotUmowy": "NIS2"},
        {"idUmowy": "id2", "nazwa": "Firma B", "przedmiotUmowy": "IOD"},
    ]

    store.append(records)

    assert store.load_seen_ids() == {"id1", "id2"}
    assert store.count == 2


def test_csv_store_append_is_incremental(tmp_path):
    store = CsvStore(str(tmp_path / "filter.csv"))
    store.append([{"idUmowy": "id1", "nazwa": "Firma A"}])
    store.append([{"idUmowy": "id2", "nazwa": "Firma B"}])

    seen = store.load_seen_ids()
    assert seen == {"id1", "id2"}

    content = (tmp_path / "filter.csv").read_text()
    assert content.count("idUmowy") == 1  # header written only once


def test_csv_store_append_empty_list_does_not_create_file(tmp_path):
    path = tmp_path / "filter.csv"
    store = CsvStore(str(path))
    store.append([])
    assert not path.exists()


def test_csv_store_missing_columns_default_to_empty(tmp_path):
    store = CsvStore(str(tmp_path / "filter.csv"))
    store.append([{"idUmowy": "id1"}])

    with open(tmp_path / "filter.csv", encoding="utf-8") as fh:
        header = fh.readline()
    assert "strony_nip" in header


def test_state_store_roundtrip(tmp_path):
    state_path = tmp_path / "state.json"
    store = StateStore(str(state_path))

    assert store.get_last_run("filter1") == ""

    store.set_last_run("filter1", "2026-07-03T10:00:00+00:00")
    assert store.get_last_run("filter1") == "2026-07-03T10:00:00+00:00"

    # New instance re-reads from disk
    store2 = StateStore(str(state_path))
    assert store2.get_last_run("filter1") == "2026-07-03T10:00:00+00:00"
    assert store2.get_last_run("unknown_filter") == ""
