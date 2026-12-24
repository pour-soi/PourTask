import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"

Item {
    id: page
    signal navigate(string name)
    readonly property int barHeight: 68
    readonly property bool tasks: appViewModel.currentView === "tasks"
    readonly property int stepWidth: 132

    function focusName() { nameField.forceActiveFocus() }
    function add() {
        if (nameField.text.trim() && appViewModel.addPerson(nameField.text)) {
            nameField.clear()
            focusName()
        }
    }

    Rectangle {
        height: page.barHeight
        width: parent.width
        color: Theme.surface
        Rectangle { width: parent.width; height: 1; anchors.bottom: parent.bottom; color: Theme.border }
        Row {
            anchors.left: parent.left
            anchors.leftMargin: Theme.s24
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.s8
            Image { width: 32; height: 32; source: appIconUrl; mipmap: true }
            Text {
                text: "PourTask"; anchors.verticalCenter: parent.verticalCenter
                color: Theme.text; font.pixelSize: 17; font.weight: Font.DemiBold
            }
        }
        Row {
            anchors.centerIn: parent
            spacing: Theme.s24
            Repeater {
                model: ["Tasks", "Appointments"]
                delegate: AbstractButton {
                    id: tab
                    required property string modelData
                    objectName: modelData.toLowerCase() + "Tab"
                    text: modelData
                    readonly property bool active: appViewModel.currentView === modelData.toLowerCase()
                    height: page.barHeight
                    horizontalPadding: Theme.s8
                    onClicked: page.navigate(modelData.toLowerCase())
                    contentItem: Text {
                        text: tab.text; font.pixelSize: 15; font.weight: Font.DemiBold
                        verticalAlignment: Text.AlignVCenter
                        color: tab.active ? Theme.text : (tab.hovered ? Theme.accent : Theme.secondary)
                    }
                    background: Rectangle {
                        color: "transparent"
                        Rectangle {
                            width: parent.width; height: 3; radius: 1
                            anchors.bottom: parent.bottom
                            color: Theme.accent; visible: tab.active || tab.activeFocus
                        }
                    }
                }
            }
        }
        WidgetIconButton {
            objectName: "settingsTab"
            iconName: "settings"
            ToolTip.text: "Settings"
            anchors.right: parent.right; anchors.rightMargin: Theme.s24
            anchors.verticalCenter: parent.verticalCenter
            highlighted: appViewModel.currentView === "settings"
            onClicked: page.navigate(highlighted ? "tasks" : "settings")
        }
    }

    ColumnLayout {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top; anchors.bottom: parent.bottom
        anchors.topMargin: page.barHeight + Theme.s24; anchors.bottomMargin: Theme.s24
        width: Math.min(780, page.width - 2 * Theme.s32)
        spacing: Theme.s16
        visible: page.tasks || appViewModel.currentView === "appointments"

        RowLayout {
            visible: page.tasks
            spacing: Theme.s8
            PourTextField {
                id: nameField
                objectName: "personName"
                placeholderText: "Add a name"
                Layout.fillWidth: true
                onAccepted: page.add()
            }
            PrimaryButton {
                objectName: "addPerson"
                text: "Add"
                iconName: "plus"
                enabled: nameField.text.trim().length > 0
                onClicked: page.add()
            }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: Theme.rLarge; color: Theme.surface; border.color: Theme.border
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 1
                spacing: 0
                RowLayout {
                    visible: page.tasks
                    Layout.fillWidth: true
                    Layout.preferredHeight: 44
                    Layout.leftMargin: Theme.s20
                    Layout.rightMargin: Theme.s12
                    spacing: 0
                    Text { text: "Name"; color: Theme.secondary; font.weight: Font.DemiBold; Layout.fillWidth: true }
                    Repeater {
                        model: ["Enroll", "Exit"]
                        delegate: Text {
                            required property string modelData
                            text: modelData; color: Theme.secondary; font.weight: Font.DemiBold
                            Layout.preferredWidth: page.stepWidth
                            horizontalAlignment: Text.AlignHCenter
                        }
                    }
                }
                Rectangle { visible: page.tasks; Layout.fillWidth: true; height: 1; color: Theme.border }
                StableListView {
                    id: activeList
                    objectName: "peopleList"
                    visible: page.tasks
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true
                    rows: appViewModel.people
                    delegate: personRow
                    EmptyState {
                        anchors.centerIn: parent
                        visible: !activeList.count
                        title: appViewModel.finishedPeople.length ? "All caught up" : "No active tasks"
                        subtitle: "Enter a name above to get started."
                    }
                }
                Rectangle { visible: page.tasks; Layout.fillWidth: true; height: 1; color: Theme.border }
                AbstractButton {
                    id: completed
                    objectName: "toggleCompleted"
                    visible: page.tasks
                    checkable: true
                    Layout.fillWidth: true; Layout.preferredHeight: 46
                    Accessible.name: "Completed"
                    contentItem: RowLayout {
                        spacing: Theme.s8
                        PourIcon {
                            Layout.leftMargin: Theme.s16
                            name: completed.checked ? "down" : "right"
                            Layout.preferredWidth: 14; Layout.preferredHeight: 14
                        }
                        Text {
                            text: "Completed"; color: completed.hovered ? Theme.accent : Theme.secondary
                            font.pixelSize: Theme.bodyText; font.weight: Font.DemiBold
                        }
                        Text { text: appViewModel.finishedPeople.length; color: Theme.dim; Layout.fillWidth: true }
                    }
                }
                StableListView {
                    objectName: "completedPeopleList"
                    visible: page.tasks && completed.checked
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(Math.max(54, contentHeight), parent.height * 0.42)
                    clip: true
                    rows: appViewModel.finishedPeople
                    delegate: personRow
                    Text { anchors.centerIn: parent; visible: !parent.count; text: "No completed tasks"; color: Theme.dim }
                }
                StableListView {
                    id: calendar
                    objectName: "appointmentList"
                    visible: !page.tasks
                    clip: true
                    Layout.fillWidth: true; Layout.fillHeight: true
                    Layout.margins: Theme.s8
                    rows: appViewModel.appointments
                    property string expanded: ""
                    onMovementEnded: if (atYEnd) appViewModel.loadMoreAppointments()
                    delegate: AbstractButton {
                        id: eventRow
                        objectName: "appointmentTitle"
                        required property var modelData
                        width: calendar.width
                        height: Math.max(48, contentItem.implicitHeight + Theme.s16)
                        horizontalPadding: Theme.s16
                        text: modelData.title
                        ToolTip.text: modelData.whenText
                        ToolTip.visible: hovered
                        ToolTip.delay: 350
                        onClicked: if (modelData.note) calendar.expanded = calendar.expanded === modelData.key ? "" : modelData.key
                        contentItem: ColumnLayout {
                            Text {
                                text: eventRow.text; textFormat: Text.PlainText; color: Theme.text
                                font.pixelSize: Theme.taskTitle; elide: Text.ElideRight; Layout.fillWidth: true
                            }
                            Text {
                                visible: eventRow.modelData.note.length > 0 && calendar.expanded === eventRow.modelData.key
                                text: eventRow.modelData.note; textFormat: Text.PlainText
                                color: Theme.secondary; wrapMode: Text.Wrap; Layout.fillWidth: true
                            }
                        }
                        background: Rectangle {
                            radius: Theme.rSmall
                            color: eventRow.hovered ? Theme.hover : "transparent"
                            Rectangle { anchors.bottom: parent.bottom; height: 1; width: parent.width; color: Theme.border }
                        }
                    }
                    EmptyState {
                        anchors.centerIn: parent
                        visible: !calendar.count
                        title: "No upcoming appointments"
                        subtitle: appViewModel.agenda && appViewModel.agenda.connected
                                  ? "" : "Connect PourAgenda in Settings."
                    }
                }
            }
        }
    }

    Component {
        id: personRow
        PersonRow {
            width: ListView.view.width
            stepWidth: page.stepWidth
            onEdit: person => {
                editor.person = person
                editName.text = person.title
                editor.removing = false
                editor.open()
            }
        }
    }

    Dialog {
        id: editor
        property var person
        property bool removing: false
        modal: true; anchors.centerIn: parent
        width: 360
        title: removing ? "Delete this name?" : "Edit name"
        onOpened: editName.forceActiveFocus()
        contentItem: ColumnLayout {
            spacing: Theme.s16
            PourTextField {
                id: editName
                objectName: "editPersonName"
                Layout.fillWidth: true; readOnly: editor.removing
                onAccepted: if (!editor.removing) saveName.clicked()
            }
            RowLayout {
                DangerButton {
                    visible: !editor.removing
                    text: "Delete"
                    onClicked: editor.removing = true
                }
                Item { Layout.fillWidth: true }
                PourButton { text: "Cancel"; onClicked: editor.close() }
                PrimaryButton {
                    id: saveName
                    text: editor.removing ? "Delete" : "Save"
                    enabled: editor.removing || editName.text.trim().length > 0
                    onClicked: {
                        if (editor.removing)
                            appViewModel.deletePerson(editor.person.taskId)
                        else if (!appViewModel.renamePerson(editor.person.taskId, editName.text))
                            return
                        editor.close()
                    }
                }
            }
        }
    }
}
