from cru_monitor.checker import CruChecker, _record_matches_criteria, _extract_strony_nip
from cru_monitor.config import FilterConfig


class FakeClient:
    def __init__(self, records=None, details=None):
        self.records = records or []
        self.details = details or {}
        self.search_calls = []

    def search_all(self, criteria, page_size=50):
        self.search_calls.append(criteria)
        for record in self.records:
            yield record

    def get_agreement(self, id_umowy):
        return self.details.get(id_umowy, {"idUmowy": id_umowy, "stronyUmowy": []})


def make_record(id_umowy, przedmiot="NIS2 wdrożenie", nazwa="Gmina X"):
    return {
        "idUmowy": id_umowy,
        "nazwa": nazwa,
        "regon": "123456789",
        "dataZawarciaUmowy": "01.07.2026",
        "dataZakonczeniaUmowy": None,
        "wartoscPrzedmiotuUmowy": 1000.0,
        "przedmiotUmowy": przedmiot,
        "statusUmowy": "Aktywna",
    }


def test_check_filter_stores_new_records(tmp_path):
    client = FakeClient(records=[make_record("id1"), make_record("id2")])
    checker = CruChecker(
        client=client,
        data_dir=str(tmp_path / "data"),
        state_path=str(tmp_path / "data" / "state.json"),
    )
    filter_config = FilterConfig(name="nis2", criteria={"przedmiotUmowy": "NIS2"})

    new_records = checker.check_filter(filter_config)

    assert {r["idUmowy"] for r in new_records} == {"id1", "id2"}
    store_path = tmp_path / "data" / "nis2.csv"
    assert store_path.exists()


def test_check_filter_skips_already_seen(tmp_path):
    client = FakeClient(records=[make_record("id1")])
    checker = CruChecker(
        client=client,
        data_dir=str(tmp_path / "data"),
        state_path=str(tmp_path / "data" / "state.json"),
    )
    filter_config = FilterConfig(name="nis2", criteria={"przedmiotUmowy": "NIS2"})

    first_run = checker.check_filter(filter_config)
    assert len(first_run) == 1

    second_run = checker.check_filter(filter_config)
    assert second_run == []


def test_check_filter_client_side_rejects_false_positive(tmp_path):
    # API "matched" it but the text doesn't actually contain our phrase
    client = FakeClient(records=[make_record("id1", przedmiot="Zakup mebli biurowych")])
    checker = CruChecker(
        client=client,
        data_dir=str(tmp_path / "data"),
        state_path=str(tmp_path / "data" / "state.json"),
    )
    filter_config = FilterConfig(name="nis2", criteria={"przedmiotUmowy": "NIS2"})

    new_records = checker.check_filter(filter_config)

    assert new_records == []


def test_check_filter_uses_date_window_on_second_run(tmp_path):
    client = FakeClient(records=[])
    checker = CruChecker(
        client=client,
        data_dir=str(tmp_path / "data"),
        state_path=str(tmp_path / "data" / "state.json"),
        overlap_days=2,
    )
    filter_config = FilterConfig(name="nis2", criteria={"przedmiotUmowy": "NIS2"})

    checker.check_filter(filter_config)
    assert "dataZmianyOd" not in client.search_calls[0]

    checker.check_filter(filter_config)
    assert "dataZmianyOd" in client.search_calls[1]


def test_check_filter_enriches_with_strony_nip(tmp_path):
    client = FakeClient(
        records=[make_record("id1")],
        details={"id1": {"idUmowy": "id1", "dataPublikacji": "02.07.2026", "stronyUmowy": [
            {"nazwa": "Kontrahent Sp. z o.o.", "nip": "7773133416"},
        ]}},
    )
    checker = CruChecker(
        client=client,
        data_dir=str(tmp_path / "data"),
        state_path=str(tmp_path / "data" / "state.json"),
    )
    filter_config = FilterConfig(name="nip_test", criteria={"nip": "7773133416"})

    new_records = checker.check_filter(filter_config)

    assert new_records[0]["strony_nip"] == "Kontrahent Sp. z o.o. (7773133416)"
    assert new_records[0]["dataPublikacji"] == "02.07.2026"


def test_check_all_isolates_errors_per_filter(tmp_path):
    class ExplodingClient(FakeClient):
        def search_all(self, criteria, page_size=50):
            raise RuntimeError("boom")

    checker = CruChecker(
        client=ExplodingClient(),
        data_dir=str(tmp_path / "data"),
        state_path=str(tmp_path / "data" / "state.json"),
    )
    filters = [FilterConfig(name="bad", criteria={"nip": "1"})]

    results = checker.check_all(filters)

    assert results == {"bad": []}


def test_record_matches_criteria_case_insensitive():
    record = make_record("id1", przedmiot="wdrożenie systemu NIS2 w urzędzie")
    assert _record_matches_criteria(record, {"przedmiotUmowy": "nis2"}) is True
    assert _record_matches_criteria(record, {"przedmiotUmowy": "RODO"}) is False


def test_record_matches_criteria_ignores_unverifiable_fields():
    record = make_record("id1")
    # nip isn't present on the list response, so it can't be re-verified
    assert _record_matches_criteria(record, {"nip": "7773133416"}) is True


def test_check_filter_or_criteria_queries_each_alternative_and_dedupes(tmp_path):
    client = FakeClient(records=[make_record("id1", przedmiot="Cyberbezpieczny Samorząd")])
    checker = CruChecker(
        client=client,
        data_dir=str(tmp_path / "data"),
        state_path=str(tmp_path / "data" / "state.json"),
    )
    filter_config = FilterConfig(
        name="cs",
        criteria={"przedmiotUmowy": ["Cyberbezpieczny Samorząd", "Cyberbezpiecznego Samorządu"]},
    )

    new_records = checker.check_filter(filter_config)

    # queried once per alternative
    assert len(client.search_calls) == 2
    # the same record (matching both queries, since FakeClient returns it
    # regardless of criteria) is only stored once
    assert len(new_records) == 1
    assert new_records[0]["idUmowy"] == "id1"


def test_record_matches_criteria_or_list_matches_any_alternative():
    record = make_record("id1", przedmiot="wdrożenie Cyberbezpiecznego Samorządu")
    assert _record_matches_criteria(
        record, {"przedmiotUmowy": ["Cyberbezpieczny Samorząd", "Cyberbezpiecznego Samorządu"]}
    ) is True
    assert _record_matches_criteria(
        record, {"przedmiotUmowy": ["RODO", "NIS2"]}
    ) is False


def test_extract_strony_nip_formats_multiple_parties():
    detail = {
        "stronyUmowy": [
            {"nazwa": "Gmina X", "nip": None},
            {"nazwa": "Firma Y", "nip": "1234567890"},
        ]
    }
    assert _extract_strony_nip(detail) == "Gmina X; Firma Y (1234567890)"
