from __future__ import annotations

import ctypes
import http.client
import json
import re
import time
from collections.abc import Callable
from email.utils import parsedate_to_datetime
from pathlib import Path

from .agenda_events import validate_event

_HOST = "camjircalojggptpqkvs.supabase.co"
_PATH = "/rest/v1/rpc/pourtask_sync_page"
_PUBLISHABLE_KEY = "sb_publishable_F4vsDXp2FdgUDkeuaq5xkw_SUiQseoz"
_LIMIT = 100

_ERRORS = {
    "auth": "Check or replace your PourAgenda read token.",
    "credentials": "Could not access the token for this Windows user.",
    "forbidden": "PourAgenda denied access. Check the connection permissions.",
    "parameters": "PourAgenda rejected the page request.",
    "endpoint": "The PourAgenda sync endpoint is unavailable.",
    "method": "PourAgenda rejected the sync method.",
    "rate_limit": "Too many requests. Please try again later.",
    "server": "PourAgenda is temporarily unavailable.",
    "network": "Cannot reach PourAgenda. Check your connection.",
    "timeout": "The PourAgenda request timed out.",
    "protocol": "PourAgenda returned an invalid response.",
    "cancelled": "Sync cancelled.",
}


class AgendaError(Exception):
    def __init__(self, code: str, retry_after: int = 0):
        self.code = code
        self.message = _ERRORS[code]
        self.retryable = code in ("network", "timeout", "rate_limit", "server")
        self.retry_after = retry_after
        super().__init__(self.message)


def _check_token(token: str) -> None:
    if not re.fullmatch("[a-f0-9]{64}", token):
        raise AgendaError("auth")


class _DataBlob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _dpapi(data: bytes, *, encrypt: bool) -> bytes:
    crypt = ctypes.windll.crypt32
    operation = crypt.CryptProtectData if encrypt else crypt.CryptUnprotectData
    buffer = ctypes.create_string_buffer(data)
    source = _DataBlob(len(data), ctypes.addressof(buffer))
    target = _DataBlob()
    # Current Windows user only. CRYPTPROTECT_UI_FORBIDDEN avoids a background prompt.
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise AgendaError("credentials")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(target.data))


class CredentialStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> str:
        try:
            data = self.path.read_bytes()
            token = _dpapi(data, encrypt=False).decode("ascii")
        except FileNotFoundError:
            return ""
        except (OSError, UnicodeError, AttributeError):
            raise AgendaError("credentials") from None
        _check_token(token)
        return token

    def save(self, token: str) -> None:
        _check_token(token)
        temporary = self.path.with_name(self.path.name + ".tmp")
        try:
            encrypted = _dpapi(token.encode("ascii"), encrypt=True)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_bytes(encrypted)
            temporary.replace(self.path)
        except (OSError, AttributeError):
            raise AgendaError("credentials") from None

    def clear(self) -> None:
        try:
            self.path.with_name(self.path.name + ".tmp").unlink(missing_ok=True)
            self.path.unlink(missing_ok=True)
        except OSError:
            raise AgendaError("credentials") from None


def _retry_delay(value: str | None) -> int:
    if not value:
        return 0
    try:
        if value.isdecimal():
            return int(value)
        return max(0, int(parsedate_to_datetime(value).timestamp() - time.time()) + 1)
    except (TypeError, ValueError, OverflowError, OSError):
        return 0


def _request(token: str, cursor: str | None) -> dict:
    # A dedicated HTTPSConnection neither follows redirects nor adds session credentials.
    connection = http.client.HTTPSConnection(_HOST, timeout=12)
    try:
        connection.request("POST", _PATH, json.dumps({"p_after_id": cursor, "p_limit": _LIMIT}),
                           {"Content-Type": "application/json", "apikey": _PUBLISHABLE_KEY,
                            "X-PourTask-Token": token})
        response = connection.getresponse()
        if response.status != 200:
            code = {400: "parameters", 401: "auth", 403: "forbidden", 404: "endpoint",
                    405: "method", 429: "rate_limit"}.get(response.status, "protocol")
            if response.status >= 500:
                code = "server"
            raise AgendaError(code, _retry_delay(response.getheader("Retry-After")))
        return json.loads(response.read().decode("utf-8"))
    except TimeoutError:
        raise AgendaError("timeout") from None
    except (OSError, http.client.HTTPException):
        raise AgendaError("network") from None
    except (ValueError, RecursionError):
        raise AgendaError("protocol") from None
    finally:
        connection.close()


def _page(token: str, cursor: str | None, cancelled: Callable[[], bool]) -> dict:
    for attempt in range(3):
        if cancelled():
            raise AgendaError("cancelled")
        try:
            return _request(token, cursor)
        except AgendaError as error:
            if not error.retryable or attempt == 2 or error.retry_after > 30:
                raise
            delay = max(2 ** attempt, error.retry_after)
            for _ in range(delay * 10):
                if cancelled():
                    raise AgendaError("cancelled")
                time.sleep(0.1)


def fetch_events(token: str, cancelled: Callable[[], bool]) -> list[dict]:
    _check_token(token)
    events = []
    cursor = None
    while True:
        page = _page(token, cursor, cancelled)
        if cancelled():
            raise AgendaError("cancelled")
        try:
            items = page["items"]
            next_id = page["next_after_id"]
            if not isinstance(items, list) or len(items) > _LIMIT:
                raise ValueError
            for event in items:
                validate_event(event)
                event_id = event["id"]
                if cursor and event_id <= cursor:
                    raise ValueError
                cursor = event_id
                events.append(event)
            if next_id is None:
                return events
            if next_id != cursor or len(items) != _LIMIT:
                raise ValueError
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            raise AgendaError("protocol") from None
