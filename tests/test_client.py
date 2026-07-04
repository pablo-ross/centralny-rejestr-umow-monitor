from unittest.mock import patch

import responses

from cru_monitor.client import CRUClient, DEFAULT_PAGE_SIZE


BASE = "https://rejestrumow.gov.pl/api-dp/v1"


@responses.activate
def test_search_nests_criteria_under_menu_glowne():
    responses.add(
        responses.POST,
        f"{BASE}/agreements/search",
        json={"content": [], "totalElements": 0, "offset": 0, "limit": 50},
        status=200,
    )

    client = CRUClient(min_request_interval=0)
    client.search({"nip": "1234567890"})

    sent_body = responses.calls[0].request.body
    import json
    assert json.loads(sent_body) == {"menuGlowne": {"nip": "1234567890"}}


@responses.activate
def test_search_all_paginates_until_total_reached():
    page1 = {
        "content": [{"idUmowy": "a"}, {"idUmowy": "b"}],
        "totalElements": 3,
        "offset": 0,
        "limit": 2,
    }
    page2 = {
        "content": [{"idUmowy": "c"}],
        "totalElements": 3,
        "offset": 2,
        "limit": 2,
    }
    responses.add(responses.POST, f"{BASE}/agreements/search", json=page1, status=200)
    responses.add(responses.POST, f"{BASE}/agreements/search", json=page2, status=200)

    client = CRUClient(min_request_interval=0)
    records = list(client.search_all({}, page_size=2))

    assert [r["idUmowy"] for r in records] == ["a", "b", "c"]
    assert len(responses.calls) == 2


@responses.activate
def test_search_all_stops_on_empty_page():
    responses.add(
        responses.POST,
        f"{BASE}/agreements/search",
        json={"content": [], "totalElements": 0, "offset": 0, "limit": DEFAULT_PAGE_SIZE},
        status=200,
    )

    client = CRUClient(min_request_interval=0)
    records = list(client.search_all({}))

    assert records == []
    assert len(responses.calls) == 1


@responses.activate
def test_get_agreement_returns_detail_json():
    responses.add(
        responses.GET,
        f"{BASE}/agreement/some-id",
        json={"idUmowy": "some-id", "stronyUmowy": []},
        status=200,
    )

    client = CRUClient(min_request_interval=0)
    detail = client.get_agreement("some-id")

    assert detail["idUmowy"] == "some-id"


@responses.activate
def test_search_throttles_between_consecutive_requests():
    responses.add(
        responses.POST,
        f"{BASE}/agreements/search",
        json={"content": [], "totalElements": 0, "offset": 0, "limit": 50},
        status=200,
    )
    responses.add(
        responses.POST,
        f"{BASE}/agreements/search",
        json={"content": [], "totalElements": 0, "offset": 0, "limit": 50},
        status=200,
    )

    client = CRUClient(min_request_interval=5)
    with patch("cru_monitor.client.time.sleep") as mock_sleep, \
         patch("cru_monitor.client.time.monotonic", side_effect=[100.0, 100.5, 101.0]):
        client.search({})
        client.search({})

    mock_sleep.assert_called_once()
    assert mock_sleep.call_args[0][0] == 4.5


@responses.activate
def test_search_retries_on_429_and_respects_retry_after():
    responses.add(
        responses.POST,
        f"{BASE}/agreements/search",
        status=429,
        headers={"Retry-After": "3"},
    )
    responses.add(
        responses.POST,
        f"{BASE}/agreements/search",
        json={"content": [], "totalElements": 0, "offset": 0, "limit": 50},
        status=200,
    )

    client = CRUClient(min_request_interval=0)
    with patch("cru_monitor.client.time.sleep") as mock_sleep:
        result = client.search({})

    assert result == {"content": [], "totalElements": 0, "offset": 0, "limit": 50}
    assert len(responses.calls) == 2
    # Retry-After (3s) is below our floor, so the floor backoff is used
    mock_sleep.assert_called_once_with(60)
