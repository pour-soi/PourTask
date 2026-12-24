import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"

Item {
    id: row
    required property var modelData
    required property int stepWidth
    signal edit(var person)
    height: 54

    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.s20; anchors.rightMargin: Theme.s12
        spacing: 0
        AbstractButton {
            id: name
            objectName: "personLabel"
            text: row.modelData.title
            Layout.fillWidth: true; Layout.fillHeight: true
            onClicked: row.edit(row.modelData)
            contentItem: Text {
                text: name.text; textFormat: Text.PlainText; elide: Text.ElideRight
                color: name.hovered ? Theme.accent : (row.modelData.exited ? Theme.secondary : Theme.text)
                font.pixelSize: Theme.taskTitle; font.weight: Font.Medium
                verticalAlignment: Text.AlignVCenter
            }
        }
        Repeater {
            model: ["Enroll", "Exit"]
            delegate: Column {
                id: step
                required property string modelData
                readonly property bool first: modelData === "Enroll"
                Layout.preferredWidth: row.stepWidth
                TaskCheckBox {
                    objectName: step.first ? "personEnroll" : "personExit"
                    anchors.horizontalCenter: parent.horizontalCenter
                    Accessible.name: step.modelData + " " + row.modelData.title
                    enabled: step.first ? !row.modelData.exited : row.modelData.enrolled
                    opacity: enabled || checked ? 1 : 0.35
                    checked: step.first ? row.modelData.enrolled : row.modelData.exited
                    onClicked: {
                        if (step.first) appViewModel.setEnrolled(row.modelData.taskId, checked)
                        else appViewModel.setExited(row.modelData.taskId, checked)
                    }
                }
                Text {
                    visible: text.length > 0
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: step.first ? row.modelData.enrolledDate : row.modelData.exitedDate
                    color: Theme.secondary; font.pixelSize: Theme.metadata
                }
            }
        }
    }
}
