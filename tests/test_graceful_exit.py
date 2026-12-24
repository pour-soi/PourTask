from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QThread, QTimer, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon
from shiboken6 import isValid

from app.platform.graceful_exit import GracefulExitController
from app.platform.single_instance import SingleInstanceGuard
from app.platform.tray import create_tray, dispose_tray
from app.settings import Settings
from app.strings import STRINGS
from app.viewmodels import AppViewModel
from app.viewmodels.settings_viewmodel import SettingsViewModel


class FakeApplication(QObject):
    def __init__(self):
        super().__init__(); self.quit_calls = 0

    def quit(self):
        self.quit_calls += 1


def _wait(predicate, timeout=2):
    application = QApplication.instance() or QApplication([])
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        application.processEvents()
        if predicate(): return
        time.sleep(.01)
    raise AssertionError("Qt condition did not complete within the timeout")


def test_repeated_exit_runs_cleanup_and_quit_once():
    QApplication.instance() or QApplication([])
    application = FakeApplication(); events = []
    controller = GracefulExitController(application)
    controller.add_cleanup(lambda: events.append("saved"))
    controller.request_exit(); controller.request_exit()
    _wait(lambda: application.quit_calls == 1)
    assert events == ["saved"] and controller.requested


def test_active_timer_and_single_instance_listener_are_closed():
    QApplication.instance() or QApplication([])
    application = FakeApplication(); controller = GracefulExitController(application)
    timer = QTimer(); timer.start(1000)
    name = f"PourTask.Exit.Test.{uuid4().hex}"
    guard = SingleInstanceGuard(name); assert guard.acquire()
    controller.add_cleanup(timer.stop); controller.add_cleanup(guard.close)
    controller.request_exit(); _wait(lambda: application.quit_calls == 1)
    assert not timer.isActive() and not guard.server.isListening()
    replacement = SingleInstanceGuard(name)
    try: assert replacement.acquire()
    finally: replacement.close()


def test_tray_exit_uses_graceful_controller(monkeypatch):
    application = QApplication.instance() or QApplication([])
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    controller = GracefulExitController(application)
    requested = []; controller.request_exit = lambda: requested.append(True)
    tray = create_tray(application, QIcon(), lambda: None, lambda: None, controller.request_exit)
    assert tray is not None
    exit_action = next(action for action in tray.contextMenu().actions() if action.text() == "Exit")
    exit_action.trigger(); _wait(lambda: requested == [True])
    dispose_tray(tray)
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def test_tray_rejects_core_application_without_native_crash():
    script = """
from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QIcon
from app.platform.tray import create_tray
application = QCoreApplication([])
try:
    create_tray(application, QIcon(), lambda: None, lambda: None, lambda: None)
except RuntimeError as error:
    assert str(error) == 'Tray creation requires the active QApplication.'
else:
    raise AssertionError('QCoreApplication was accepted for tray creation')
"""
    environment = os.environ.copy(); environment["QT_QPA_PLATFORM"] = "offscreen"
    result = subprocess.run(
        [sys.executable, "-X", "faulthandler", "-c", script],
        cwd=Path(__file__).parents[1], env=environment, capture_output=True, text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr


def test_tray_creation_and_destruction_is_stable_for_100_cycles(monkeypatch):
    application = QApplication.instance() or QApplication([])
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    requested = []
    for iteration in range(100):
        destroyed = []
        tray = create_tray(
            application, QIcon(), lambda: None, lambda: None,
            lambda: requested.append(iteration),
        )
        assert tray is not None and tray.thread() == application.thread()
        menu = tray.contextMenu()
        tray.destroyed.connect(lambda: destroyed.append("tray"))
        menu.destroyed.connect(lambda: destroyed.append("menu"))
        next(action for action in menu.actions() if action.text() == "Exit").trigger()
        dispose_tray(tray)
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        application.processEvents()
        assert destroyed == ["menu", "tray"]
        assert not isValid(menu) and not isValid(tray)
    assert requested == list(range(100))


def test_tray_creation_is_rejected_off_gui_thread(monkeypatch):
    application = QApplication.instance() or QApplication([])
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    errors = []

    class Worker(QThread):
        def run(self):
            try:
                create_tray(application, QIcon(), lambda: None, lambda: None, lambda: None)
            except RuntimeError as error:
                errors.append(str(error))

    worker = Worker(); worker.start(); assert worker.wait(2000)
    assert errors == ["Tray creation must run on the GUI thread."]


def _qml_window(repository, tmp_path, close_behavior):
    application = QApplication.instance() or QApplication([])
    settings = Settings(tmp_path / "settings.json"); settings.values["close_behavior"] = close_behavior; settings.save()
    view_model = SettingsViewModel(settings, tmp_path / "PourTask.exe")
    requested = []
    engine = QQmlApplicationEngine(); warnings = []
    engine.warnings.connect(lambda items: warnings.extend(item.toString() for item in items))
    engine._app_view_model = AppViewModel(repository); engine._settings_view_model = view_model
    view_model.exitRequested.connect(engine._app_view_model.requestExit)
    engine._app_view_model.exitApproved.connect(lambda: requested.append(True))
    engine.rootContext().setContextProperty("appViewModel", engine._app_view_model)
    engine.rootContext().setContextProperty("settingsViewModel", view_model)
    engine.rootContext().setContextProperty("strings", STRINGS)
    engine.rootContext().setContextProperty("appVersion", "test")
    engine.rootContext().setContextProperty("appIconUrl", "")
    engine.rootContext().setContextProperty("launchHidden", False)
    engine.rootContext().setContextProperty("trayAvailable", True)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).parents[1] / "app" / "qml" / "Main.qml")))
    assert engine.rootObjects()
    window = engine.rootObjects()[0]; window.show(); application.processEvents(); QTest.qWait(50)
    return application, engine, window, requested, warnings


def test_close_to_tray_hides_window_without_requesting_exit(repository, tmp_path):
    application, engine, window, requested, _ = _qml_window(repository, tmp_path, "tray")
    engine._app_view_model.beginNewTask(); draft = engine._app_view_model.draft
    engine._app_view_model.updateDraft("Tray draft", "", draft["scheduledDate"], draft["dueDate"], draft["assignedMonth"], False)
    window.close(); application.processEvents()
    assert not window.isVisible() and requested == []
    assert engine._app_view_model.draft["title"] == "Tray draft"
    engine.deleteLater()


def test_close_behavior_exit_requests_graceful_termination(repository, tmp_path):
    application, engine, window, requested, warnings = _qml_window(repository, tmp_path, "exit")
    window.close(); application.processEvents()
    assert requested == [True], "\n".join(warnings)
    window.hide(); engine.deleteLater()


def test_close_behavior_exit_requires_resolution_for_dirty_draft(repository, tmp_path):
    application, engine, window, requested, _ = _qml_window(repository, tmp_path, "exit")
    engine._app_view_model.beginNewTask(); draft = engine._app_view_model.draft
    engine._app_view_model.updateDraft("Exit draft", "", draft["scheduledDate"], draft["dueDate"], draft["assignedMonth"], False)
    window.close(); application.processEvents()
    assert requested == [] and engine._app_view_model.unsavedPromptVisible
    prompt = window.findChild(QObject, "unsavedChangesDialog")
    assert window.isVisible() and prompt.property("opened")
    engine._app_view_model.resolveUnsavedChanges("cancel")
    assert engine._app_view_model.draft["title"] == "Exit draft"
    window.hide(); engine.deleteLater()


def test_saved_draft_closes_without_a_stale_prompt(repository, tmp_path):
    application, engine, window, requested, _ = _qml_window(repository, tmp_path, "exit")
    engine._app_view_model.beginNewTask(); draft = engine._app_view_model.draft
    engine._app_view_model.updateDraft(
        "Saved draft", "", draft["scheduledDate"], draft["dueDate"],
        draft["assignedMonth"], False,
    )
    row_id = engine._app_view_model.saveDraft()["taskId"]
    assert engine._app_view_model.draft["taskId"] == row_id
    window.close(); application.processEvents()
    prompt = window.findChild(QObject, "unsavedChangesDialog")
    assert requested == [True] and not prompt.property("opened")
    window.hide(); engine.deleteLater()
