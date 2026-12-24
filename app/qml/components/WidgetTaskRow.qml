import QtQuick
import QtQuick.Controls
import "../theme"

Rectangle {
    id: row
    objectName: "widgetTaskRow"
    required property var modelData
    required property int stageWidth
    signal enrollChangedByUser(bool checked)
    signal exitChangedByUser(bool checked)
    signal interactionChanged(bool active)

    width: ListView.view ? ListView.view.width : 0
    z: 2
    radius: Theme.rSmall
    color: hover.hovered ? Theme.hover : "transparent"
    HoverHandler { id: hover }

    Text {
        objectName: "widgetTaskTitle"
        anchors.left: parent.left
        anchors.leftMargin: Theme.s4
        anchors.right: enroll.left
        anchors.verticalCenter: parent.verticalCenter
        text: row.modelData.title
        textFormat: Text.PlainText
        color: Theme.text
        font.pixelSize: Theme.bodyText
        elide: Text.ElideRight
        maximumLineCount: 1
    }

    TaskCheckBox {
        id: enroll
        objectName: "widgetEnroll"
        anchors.right: exitBox.left
        width: row.stageWidth
        height: parent.height
        indicatorSize: 16
        checked: row.modelData.enrolled
        onToggled: row.enrollChangedByUser(checked)
        onPressedChanged: row.interactionChanged(pressed)
        Accessible.name: "Enroll " + row.modelData.title
        ToolTip.visible: hovered && checked
        ToolTip.text: row.modelData.enrolledDate
    }
    TaskCheckBox {
        id: exitBox
        objectName: "widgetExit"
        anchors.right: parent.right
        width: row.stageWidth
        height: parent.height
        indicatorSize: 16
        enabled: row.modelData.enrolled
        opacity: enabled ? 1 : 0.35
        onToggled: row.exitChangedByUser(checked)
        onPressedChanged: row.interactionChanged(pressed)
        Accessible.name: "Exit " + row.modelData.title
    }
}
