from datetime import date, timedelta

from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtTest import QTest

from app.database.agenda import reconcile
from test_agenda_events import event
from test_window_layout import _load_main_and_widget, _visual_items_with_name


def _click(window, item):
    point = item.mapToScene(QPoint(round(item.width()/2), round(item.height()/2))).toPoint()
    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
    QTest.qWait(70)


def test_people_and_appointments_stay_separate_in_both_windows(repository, tmp_path):
    day = date.today() + timedelta(days=2)
    appointment = event(title="Visit", starts_at=f"{day}T17:00:00Z", ends_at=f"{day}T18:00:00Z",
                        intended_local_start=f"{day}T09:00:00", intended_local_end=f"{day}T10:00:00")
    reconcile(repository.database, [appointment])
    app, engine, vm, _, window, widget = _load_main_and_widget(repository, tmp_path)
    widget.show()
    window.requestActivate()
    window.setWidth(720)
    window.setHeight(520)
    QTest.qWait(100)
    assert vm.currentView == "tasks" and not vm.hasPrevious
    assert not window.findChild(QObject, "sidebarPanel").property("visible")
    assert not window.findChild(QObject, "completedPeopleList").property("visible")
    assert widget.findChild(QObject, "widgetAppointmentList").property("count") == 1
    tasks = widget.findChild(QObject, "widgetTaskList")
    assert tasks.property("count") == 0
    window.focusName()
    QTest.qWait(50)
    field = window.findChild(QObject, "personName")
    assert field.property("activeFocus")
    for name in ("Anna", "Ben"):
        field.setProperty("text", name)
        QTest.keyClick(window, Qt.Key_Return)
        QTest.qWait(40)
        assert not field.property("text")
    assert tasks.property("count") == 2
    active = window.findChild(QObject, "peopleList")

    def buttons(parent, name):
        return sorted(_visual_items_with_name(parent, name), key=lambda item: item.mapToScene(QPoint()).y())

    assert not buttons(active, "personExit")[0].isEnabled()
    _click(window, buttons(active, "personEnroll")[0])
    assert [i["title"] for i in vm.people] == ["Ben", "Anna"]
    assert vm.people[1]["enrolledDate"]
    _click(window, buttons(active, "personExit")[1])
    assert tasks.property("count") == 1 and len(vm.finishedPeople) == 1
    _click(window, window.findChild(QObject, "toggleCompleted"))
    done = window.findChild(QObject, "completedPeopleList")
    assert buttons(done, "personLabel")[0].property("text") == "Anna"
    _click(window, buttons(done, "personExit")[0])
    assert tasks.property("count") == 2 and not vm.finishedPeople
    _click(window, buttons(window.contentItem(), "appointmentsTab")[0])
    assert vm.currentView == "appointments" and not active.property("visible")
    assert [item.property("text") for item in buttons(window.contentItem(), "appointmentTitle")] == ["Visit"]
    reconcile(repository.database, [])
    vm.refreshAppointments()
    app.processEvents()
    assert not vm.appointments and tasks.property("count") == 2 and len(repository.people()) == 2
    assert widget.findChild(QObject, "widgetAppointmentList").property("count") == 0
    assert not [w for w in engine._warnings if "Error:" in w or "Unable to assign" in w]
    widget.close()
    window.close()
    app.processEvents()
