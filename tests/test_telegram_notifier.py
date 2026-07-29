import responses

from cru_monitor.telegram_notifier import TelegramNotifier


def test_notify_new_records_returns_true_when_empty():
    notifier = TelegramNotifier("token", "chat")
    assert notifier.notify_new_records("Label", []) is True


@responses.activate
def test_notify_new_records_sends_formatted_message():
    responses.add(
        responses.POST,
        "https://api.telegram.org/bottoken/sendMessage",
        json={"ok": True},
        status=200,
    )
    notifier = TelegramNotifier("token", "chat")
    records = [
        {
            "nazwa": "URZĄD GMINY DOPIEWO",
            "przedmiotUmowy": "Wdrożenie NIS2",
            "wartoscPrzedmiotuUmowy": 5000.0,
            "dataZawarciaUmowy": "01.07.2026",
            "strony_nip": "URZĄD GMINY DOPIEWO (7772006905); Firma Y (1234567890)",
        }
    ]

    result = notifier.notify_new_records("Przedmiot umowy: NIS2", records)

    assert result is True
    sent_text = responses.calls[0].request.body
    assert b"GMINY DOPIEWO" in sent_text
    assert b"NIS2" in sent_text


@responses.activate
def test_notify_new_records_skips_non_allowlisted_nip():
    responses.add(
        responses.POST,
        "https://api.telegram.org/bottoken/sendMessage",
        json={"ok": True},
        status=200,
    )
    notifier = TelegramNotifier("token", "chat")
    records = [
        {
            "nazwa": "Gmina X",
            "przedmiotUmowy": "Wdrożenie NIS2",
            "strony_nip": "Gmina X (1112223344)",
        }
    ]

    result = notifier.notify_new_records("Przedmiot umowy: NIS2", records)

    assert result is True
    assert len(responses.calls) == 0


@responses.activate
def test_send_message_returns_false_on_error():
    responses.add(
        responses.POST,
        "https://api.telegram.org/bottoken/sendMessage",
        json={"ok": False},
        status=400,
    )
    notifier = TelegramNotifier("token", "chat")
    assert notifier.send_message("hello") is False


@responses.activate
def test_test_connection_success():
    responses.add(
        responses.GET,
        "https://api.telegram.org/bottoken/getMe",
        json={"ok": True, "result": {"username": "my_bot"}},
        status=200,
    )
    notifier = TelegramNotifier("token", "chat")
    assert notifier.test_connection() is True
