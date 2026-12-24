import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"

SettingsSection {
    id: section
    required property var sync
    objectName: "agendaSettingsSection"
    title: "POURAGENDA SYNC"
    description: "Read-only appointments. Use a token for the same Agenda account. Disconnecting keeps your local calendar."

    Connections {
        target: section.sync
        function onTokenSaved() { token.clear() }
    }
    Text {
        text: section.sync.status
        color: Theme.text
        font.pixelSize: Theme.bodyText
        wrapMode: Text.WordWrap
        Layout.fillWidth: true
    }
    Text {
        visible: section.sync.lastSuccess !== ""
        text: "Last sync  " + section.sync.lastSuccess
        color: Theme.secondary
        font.pixelSize: Theme.metadata
    }
    CheckBox {
        text: "Sync automatically every 5 minutes"
        checked: section.sync.autoSync
        onToggled: section.sync.setAutoSync(checked)
    }
    PourTextField {
        id: token
        objectName: "agendaToken"
        Layout.fillWidth: true
        enabled: !section.sync.busy
        echoMode: TextInput.Password
        placeholderText: section.sync.connected ? "New token for this account" : "Personal read-only token"
        onAccepted: if (text.trim()) section.sync.connectToken(text)
    }
    Flow {
        Layout.fillWidth: true
        spacing: Theme.s8
        enabled: !section.sync.busy
        PrimaryButton {
            objectName: "agendaConnect"
            text: section.sync.connected ? "Replace token" : "Connect"
            enabled: token.text.trim().length > 0
            onClicked: section.sync.connectToken(token.text)
        }
        PourButton {
            text: "Test connection"
            enabled: section.sync.connected || token.text.trim().length > 0
            onClicked: section.sync.testConnection(token.text)
        }
        PourButton {
            text: "Sync now"
            enabled: section.sync.connected
            onClicked: section.sync.syncNow()
        }
        PourButton {
            text: "Disconnect"
            visible: section.sync.connected
            onClicked: {
                token.clear()
                section.sync.disconnectAccount()
            }
        }
    }
}
