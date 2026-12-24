from __future__ import annotations

from calendar import monthrange
from datetime import date
from threading import Event, Thread
from time import monotonic

from PySide6.QtCore import QDateTime, QObject, Property, Qt, QTimer, Signal, Slot
from PySide6.QtNetwork import QNetworkInformation

from app.database import Database
from app.database.agenda import expanded_through, extend_month, last_success, reconcile
from app.services.agenda_client import AgendaError, CredentialStore, fetch_events
from app.settings import Settings


class AgendaSyncViewModel(QObject):
    changed = Signal()
    synced = Signal()
    tokenSaved = Signal()
    _finished = Signal(str, bool, str, str, object)

    def __init__(self, database: Database, settings: Settings, store: CredentialStore):
        super().__init__()
        self._database = database
        self._settings = settings
        self._store = store
        self._busy = self._connected = self._paused = False
        self._status = self._last = ""
        self._through = self._pending_month = None
        self._stop = Event()
        self._worker = None
        self._retry_at = 0
        self._timer = QTimer(self)
        self._timer.setInterval(300_000)
        self._timer.timeout.connect(self._automatic)
        self._finished.connect(self._complete, Qt.QueuedConnection)
        try:
            self._connected = bool(store.load())
            if self._connected:
                self._status = AgendaError("auth").message if self._auth_paused else "Connected"
        except AgendaError as error:
            self._status = error.message
        self._read_last()

    @Property(bool, notify=changed)
    def busy(self): return self._busy

    @Property(bool, notify=changed)
    def connected(self): return self._connected

    @Property(bool, notify=changed)
    def autoSync(self): return self._settings.values["agenda_auto_sync"]

    @Property(str, notify=changed)
    def status(self): return self._status or "Not connected"

    @Property(str, notify=changed)
    def lastSuccess(self): return self._last

    @property
    def _auth_paused(self):
        return self._settings.values["agenda_auth_paused"]

    def _read_last(self):
        try:
            timestamp = QDateTime.fromString(last_success(self._database), Qt.ISODate)
            self._last = timestamp.toLocalTime().toString("MM/dd/yyyy HH:mm")
            self._through = expanded_through(self._database)
        except Exception:
            self._status = "Could not read the last sync time."

    def start(self):
        if QNetworkInformation.loadDefaultBackend():
            QNetworkInformation.instance().reachabilityChanged.connect(self._reachability)
        self._timer.start()
        self._automatic()

    def _reachability(self, state):
        if state == QNetworkInformation.Reachability.Online:
            self._automatic()

    def _automatic(self):
        if self.autoSync and not self._auth_paused:
            self.syncNow()
        self.ensureMonth(date.today().strftime("%Y-%m"))

    def shutdown(self):
        self._stop.set()
        self._timer.stop()
        if self._worker:
            self._worker.join(timeout=0.5)

    def setPaused(self, paused: bool):
        self._paused = paused
        if not paused:
            self._read_last()
            self._extend_pending()
            self.changed.emit()

    @Slot(str)
    def ensureMonth(self, month):
        try:
            first = date.fromisoformat(month + "-01")
        except ValueError:
            return
        through = first.replace(day=monthrange(first.year, first.month)[1])
        if self._pending_month is None or through > self._pending_month:
            self._pending_month = through
        self._extend_pending()

    def _extend_pending(self):
        if self.busy or self._paused or not self._pending_month:
            return
        through, self._pending_month = self._pending_month, None
        if self._through and through > self._through:
            self._begin("extend", "", through)

    def _save_setting(self, key, value):
        if self._settings.values[key] != value:
            self._settings.values[key] = value
            try:
                self._settings.save()
            except OSError:
                self._status = "Could not save sync preferences."

    @Slot(bool)
    def setAutoSync(self, enabled):
        self._save_setting("agenda_auto_sync", enabled)
        self.changed.emit()
        if enabled:
            self._automatic()

    @Slot(str)
    def connectToken(self, token):
        self._begin("connect", token.strip())

    @Slot(str)
    def testConnection(self, token):
        self._begin("test" if token.strip() else "test_saved", token.strip())

    @Slot()
    def syncNow(self):
        if self.connected:
            self._begin("sync", "")

    @Slot()
    def disconnectAccount(self):
        if self.busy or self._paused:
            return
        try:
            self._store.clear()
            self._connected = False
            self._status = "Disconnected"
            self._save_setting("agenda_auth_paused", False)
        except AgendaError as error:
            self._status = error.message
        self.changed.emit()

    def _begin(self, action, token, through=None):
        if self.busy or self._paused or self._stop.is_set():
            return
        if action != "extend" and monotonic() < self._retry_at:
            self._status = AgendaError("rate_limit").message
            self.changed.emit()
            return
        self._busy = True
        if action != "extend":
            self._status = "Testing connection…" if action.startswith("test") else "Syncing…"
        self._worker = Thread(target=self._run, args=(action, token, through), daemon=True)
        self._worker.start()
        self.changed.emit()

    def _run(self, action, token, through):
        cancelled = self._stop.is_set
        saved = False
        code = message = ""
        delay = 0
        try:
            if action == "extend":
                extend_month(self._database, through, cancelled)
            else:
                if action in ("sync", "test_saved"):
                    token = self._store.load()
                if not token:
                    raise AgendaError("auth")
                records = fetch_events(token, cancelled)
                if cancelled():
                    return
                if action == "connect":
                    self._store.save(token)
                    saved = True
                if action in ("connect", "sync"):
                    reconcile(self._database, records, cancelled)
        except AgendaError as error:
            code, message = error.code, error.message
            if error.retryable:
                delay = error.retry_after
        except Exception:
            code, message = "local", "Could not sync local tasks. Please try again."
        if not cancelled():
            self._finished.emit(action, saved, code, message, delay)

    @Slot(str, bool, str, str, object)
    def _complete(self, action, saved, code, message, delay):
        if self._stop.is_set():
            return
        self._busy = False
        if delay:
            self._retry_at = int(monotonic()) + delay + 1
        if message or action != "extend":
            self._status = message or ("Connection successful" if action.startswith("test") else "Up to date")
        if saved:
            self._connected = True
            self.tokenSaved.emit()
        if saved or (action in ("sync", "test_saved") and (not code or code == "auth")):
            self._save_setting("agenda_auth_paused", code == "auth")
        if not code and action in ("connect", "sync", "extend"):
            self._read_last()
            self.synced.emit()
        self._extend_pending()
        self.changed.emit()
