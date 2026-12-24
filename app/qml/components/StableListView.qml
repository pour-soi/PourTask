import QtQuick
import QtQuick.Controls.Basic as Basic
import "../theme"

ListView {
    required property var rows
    Basic.ScrollBar.vertical: Basic.ScrollBar {
        id: scroll
        width: Theme.s4
        padding: 0
        background: null
        contentItem: Rectangle {
            radius: 2
            color: scroll.pressed ? Theme.accent : (scroll.hovered ? Theme.dim : Theme.borderStrong)
        }
    }
    onRowsChanged: {
        // Replacing a QVariantList resets the view to the first row.
        const offset = contentY - originY
        model = rows
        if (offset > 0) {
            forceLayout()
            contentY = originY + Math.max(0, Math.min(offset, contentHeight - height))
        }
    }
}
