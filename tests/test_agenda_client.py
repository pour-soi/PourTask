from __future__ import annotations

import json
import socket
import sys
from unittest.mock import Mock
from uuid import UUID

import pytest

from app.services import agenda_client as client
from app.services.agenda_client import AgendaError, CredentialStore, fetch_events

TOKEN = "a" * 64


def event(index):
    return dict(id=str(UUID(int=index)), title="Private fixture", kind="work",
                starts_at="2026-12-17T10:00:00Z", ends_at="2026-12-17T11:00:00Z",
                all_day=False, timezone="UTC", status="confirmed", archived=False,
                intended_local_start="2026-12-17T10:00:00", intended_local_end="2026-12-17T11:00:00",
                updated_at="2026-12-16T12:00:00Z", series_id=None, original_occurrence_start=None,
                recurrence_frequency=None, recurrence_interval=None, recurrence_count=None, recurrence_until=None)


def reply(data, status=200, delay=None):
    response = Mock(status=status)
    response.getheader.return_value = delay
    response.read.return_value = data if isinstance(data, bytes) else json.dumps(data).encode()
    return response


@pytest.fixture
def connection(monkeypatch):
    transport = Mock()
    monkeypatch.setattr(client.http.client, "HTTPSConnection", transport)
    monkeypatch.setattr(client.time, "sleep", Mock())
    return transport


@pytest.mark.parametrize("count", [0, 1, 500, 502, 1003])
def test_complete_scan_only_calls_read_rpc_and_always_restarts_at_null(connection, count):
    rows = [event(i) for i in range(count)]
    pages = [rows[i:i+100] for i in range(0, count, 100)] or [[]]
    cursors = [page[-1]["id"] for page in pages[:-1]]
    connection.return_value.getresponse.side_effect = [
        reply({"items": page, "next_after_id": cursor})
        for page, cursor in zip(pages, cursors + [None])
    ] * 2
    for _ in range(2):
        assert fetch_events(TOKEN, lambda: False) == rows
    calls = connection.return_value.request.call_args_list
    assert len(calls) == len(pages) * 2
    for call, expected_cursor in zip(calls, ([None] + cursors) * 2):
        method, path, body, headers = call.args
        assert (method, path) == ("POST", "/rest/v1/rpc/pourtask_sync_page")
        assert json.loads(body) == {"p_after_id": expected_cursor, "p_limit": 100}
        assert set(headers) == {"apikey", "X-PourTask-Token", "Content-Type"}
        assert headers["X-PourTask-Token"] == TOKEN
        assert headers["apikey"].startswith("sb_publishable_")
    assert all(call.args == ("camjircalojggptpqkvs.supabase.co",) for call in connection.call_args_list)
    assert connection.return_value.close.call_count == len(calls)


@pytest.mark.parametrize(("status", "code"), [
    (307, "protocol"), (400, "parameters"), (401, "auth"), (403, "forbidden"),
    (404, "endpoint"), (405, "method"), (429, "rate_limit"), (503, "server"),
])
def test_http_errors_never_redirect_or_show_server_details(connection, status, code, caplog):
    connection.return_value.getresponse.return_value = reply({"message": TOKEN}, status)
    with pytest.raises(AgendaError) as error:
        fetch_events(TOKEN, lambda: False)
    assert error.value.code == code
    assert connection.call_count == (3 if status in (429, 503) else 1)
    assert TOKEN not in str(error.value) + caplog.text


@pytest.mark.parametrize("page", [
    b"invalid", [], None, {}, {"items": []}, {"next_after_id": None},
    {"items": [event(1), event(1)], "next_after_id": None},
    {"items": [event(2), event(1)], "next_after_id": None},
    {"items": [{}], "next_after_id": None},
    {"items": [], "next_after_id": "wrong"},
    {"items": [event(i) for i in range(100)], "next_after_id": event(98)["id"]},
])
def test_bad_page_never_becomes_empty_import(connection, page):
    connection.return_value.getresponse.return_value = reply(page)
    with pytest.raises(AgendaError) as error:
        fetch_events(TOKEN, lambda: False)
    assert error.value.code == "protocol"
    assert connection.call_count == 1


@pytest.mark.parametrize(("fault", "code"), [(socket.gaierror(), "network"), (TimeoutError(), "timeout")])
def test_interrupted_second_page_never_returns_partial_results(connection, fault, code):
    rows = [event(i) for i in range(100)]
    cursor = rows[-1]["id"]
    first = reply({"items": rows, "next_after_id": cursor})
    connection.return_value.getresponse.side_effect = [first, fault, fault, fault]
    with pytest.raises(AgendaError) as error:
        fetch_events(TOKEN, lambda: False)
    assert error.value.code == code
    assert [json.loads(call.args[2])["p_after_id"] for call in
            connection.return_value.request.call_args_list] == [None, cursor, cursor, cursor]


def test_long_retry_after_returned_to_scheduler(connection):
    connection.return_value.getresponse.return_value = reply({}, 429, "120")
    with pytest.raises(AgendaError) as error:
        fetch_events(TOKEN, lambda: False)
    assert error.value.retry_after == 120
    assert connection.call_count == 1


def test_retry_recovers_without_restarting_scan(connection):
    rows = [event(i) for i in range(100)]
    cursor = rows[-1]["id"]
    connection.return_value.getresponse.side_effect = [
        reply({"items": rows, "next_after_id": cursor}),
        reply({}, 429, "2"),
        reply({"items": [event(100)], "next_after_id": None}),
    ]
    assert fetch_events(TOKEN, lambda: False) == rows + [event(100)]
    assert sum(call.args[0] for call in client.time.sleep.call_args_list) == pytest.approx(2)


def test_repeated_page_rejected(connection):
    rows = [event(i) for i in range(100)]
    first = reply({"items": rows, "next_after_id": rows[-1]["id"]})
    connection.return_value.getresponse.side_effect = [first, first]
    with pytest.raises(AgendaError) as error:
        fetch_events(TOKEN, lambda: False)
    assert error.value.code == "protocol"
    assert connection.call_count == 2


def test_cancel_after_response_or_bad_local_token(connection):
    connection.return_value.getresponse.return_value = reply({"items": [], "next_after_id": None})
    with pytest.raises(AgendaError) as error:
        fetch_events(TOKEN, Mock(side_effect=[False, True]))
    assert error.value.code == "cancelled"
    for token in ("", "bad token", TOKEN + "\n"):
        with pytest.raises(AgendaError) as error:
            fetch_events(token, lambda: False)
        assert error.value.code == "auth"
    assert connection.call_count == 1


@pytest.mark.skipif(sys.platform != "win32", reason="Windows DPAPI")
def test_user_protected_token_replacement_and_removal(tmp_path, caplog):
    path = tmp_path / "agenda.dat"
    store = CredentialStore(path)
    assert store.load() == ""
    store.save(TOKEN)
    assert TOKEN.encode() not in path.read_bytes()
    assert CredentialStore(path).load() == TOKEN
    store.save("f" * 64)
    assert store.load() == "f" * 64
    path.write_bytes(b"corrupt")
    with pytest.raises(AgendaError) as error:
        store.load()
    assert error.value.code == "credentials"
    assert TOKEN not in caplog.text
    store.clear()
    assert not list(tmp_path.iterdir())
