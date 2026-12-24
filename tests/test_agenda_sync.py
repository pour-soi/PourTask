from datetime import date
from threading import Event, get_ident
from time import monotonic, sleep
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtNetwork import QNetworkInformation
from PySide6.QtWidgets import QApplication

from app.services.agenda_client import AgendaError
from app.settings import Settings
from app.viewmodels import agenda_sync


class MemoryStore:
    token = ""

    def load(self):
        return self.token

    def save(self, token):
        self.token = token

    def clear(self):
        self.token = ""


@pytest.fixture
def store():
    return MemoryStore()


@pytest.fixture
def fetch(monkeypatch):
    request = Mock(return_value=[])
    monkeypatch.setattr(agenda_sync, "fetch_events", request)
    return request


@pytest.fixture
def create_vm(tmp_path, database, store, fetch):
    app = QApplication.instance() or QApplication([])
    models = []

    def create():
        vm = agenda_sync.AgendaSyncViewModel(database, Settings(tmp_path / "settings.json"), store)
        models.append(vm)
        vm.start()
        return vm

    yield create
    for model in models:
        model.shutdown()
    app.processEvents()


def wait_for_sync(vm):
    deadline = monotonic() + 3
    while vm.busy and monotonic() < deadline:
        QApplication.processEvents()
        sleep(0.002)
    assert not vm.busy, vm.status


def test_connect_tests_read_only_before_saving_and_syncing(create_vm, fetch, store, tmp_path):
    vm = create_vm()
    vm.syncNow()
    assert not vm.connected and not vm.lastSuccess and not fetch.called
    vm.testConnection("private-token")
    wait_for_sync(vm)
    assert not vm.connected and not vm.lastSuccess and not store.token
    imported = []
    vm.synced.connect(lambda: imported.append(get_ident()))
    vm.connectToken("private-token")
    wait_for_sync(vm)
    assert vm.connected and store.token == "private-token" and vm.lastSuccess
    assert imported == [get_ident()]
    fetch.side_effect = AgendaError("auth")
    vm.connectToken("invalid-token")
    wait_for_sync(vm)
    assert store.token == "private-token" and vm.status == AgendaError("auth").message
    vm.setAutoSync(False)
    assert "private-token" not in (tmp_path / "settings.json").read_text()
    vm.shutdown()
    fetch.reset_mock(side_effect=True)
    restarted = create_vm()
    assert not restarted.autoSync and not fetch.called
    restarted.syncNow()
    wait_for_sync(restarted)
    assert fetch.call_count == 1
    last = restarted.lastSuccess
    restarted.disconnectAccount()
    assert not store.token and not restarted.connected and restarted.lastSuccess == last


def test_network_and_timer_recover_but_revoked_token_stays_paused_after_restart(create_vm, store, fetch):
    store.token = "saved"
    fetch.side_effect = [AgendaError("network"), [], AgendaError("auth"), [], []]
    vm = create_vm()
    wait_for_sync(vm)
    assert vm.status == AgendaError("network").message and not vm.lastSuccess
    vm._reachability(QNetworkInformation.Reachability.Online)
    wait_for_sync(vm)
    assert vm.lastSuccess
    timer = vm.findChild(QTimer)
    assert timer.isActive() and timer.interval() == 300_000
    timer.timeout.emit()
    wait_for_sync(vm)
    assert vm.status == AgendaError("auth").message
    timer.timeout.emit()
    vm.shutdown()
    restarted = create_vm()
    assert not restarted.busy and fetch.call_count == 3 and restarted.lastSuccess
    restarted.connectToken("replacement")
    wait_for_sync(restarted)
    restarted.findChild(QTimer).timeout.emit()
    wait_for_sync(restarted)
    assert fetch.call_count == 5 and store.token == "replacement"


def test_blocking_request_runs_off_ui_thread_excludes_overlaps_and_cancels_on_exit(
    create_vm, store, fetch, monkeypatch
):
    started, stopped = Event(), Event()
    main = get_ident()

    def blocking_request(token, cancelled):
        assert get_ident() != main
        started.set()
        deadline = monotonic() + 3
        while not cancelled() and monotonic() < deadline:
            sleep(0.002)
        stopped.set()
        return []

    reconcile = Mock()
    monkeypatch.setattr(agenda_sync, "reconcile", reconcile)
    fetch.side_effect = blocking_request
    vm = create_vm()
    vm.setPaused(True)
    vm.connectToken("paused")
    assert not vm.busy and not fetch.called
    vm.setPaused(False)
    vm.connectToken("candidate")
    assert started.wait(1) and vm.busy
    vm.connectToken("second")
    vm.testConnection("third")
    vm.disconnectAccount()
    vm.shutdown()
    assert stopped.wait(1) and not store.token and fetch.call_count == 1
    reconcile.assert_not_called()


def test_database_error_never_leaks_private_content_or_reports_success(
    create_vm, fetch, store, monkeypatch, capsys
):
    store.token = "private-token"
    monkeypatch.setattr(agenda_sync, "reconcile", Mock(side_effect=RuntimeError("private-title")))
    vm = create_vm()
    wait_for_sync(vm)
    assert not vm.lastSuccess and "Could not" in vm.status
    assert "private" not in vm.status + "".join(capsys.readouterr())


def test_timer_respects_server_retry_after(create_vm, store, fetch, monkeypatch):
    store.token = "saved"
    fetch.side_effect = [AgendaError("rate_limit", retry_after=700), []]
    clock = Mock(return_value=0)
    monkeypatch.setattr(agenda_sync, "monotonic", clock)
    vm = create_vm()
    wait_for_sync(vm)
    clock.return_value = 300
    vm.findChild(QTimer).timeout.emit()
    assert fetch.call_count == 1 and not vm.busy
    clock.return_value = 701
    vm.findChild(QTimer).timeout.emit()
    wait_for_sync(vm)
    assert fetch.call_count == 2 and vm.lastSuccess


def test_disconnected_month_extension_is_local_and_processes_queued_month(create_vm, fetch, monkeypatch):
    through = date(2099, 12, 31)
    calls = []
    main = get_ident()

    def extend(database, end, cancelled):
        nonlocal through
        assert get_ident() != main
        calls.append(end)
        through = end

    monkeypatch.setattr(agenda_sync, "expanded_through", lambda database: through)
    monkeypatch.setattr(agenda_sync, "extend_month", extend)
    vm = create_vm()
    refreshed = []
    vm.synced.connect(lambda: refreshed.append(through))
    vm.ensureMonth("2100-02")
    vm.ensureMonth("2101-04")
    wait_for_sync(vm)
    vm.ensureMonth("2100-03")
    assert not vm.busy and not fetch.called and not vm.lastSuccess
    assert refreshed == calls == [date(2100, 2, 28), date(2101, 4, 30)]
