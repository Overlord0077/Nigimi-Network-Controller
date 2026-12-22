import QtQuick
import "../components"

// Что запускается вместе с Windows. Выключенное остаётся в списке, его можно вернуть.
Item {
    Component.onCompleted: Startup.refresh()
    ListView {
        id: list
        anchors { fill: parent; leftMargin: -12; rightMargin: -14 }
        leftMargin: 12; rightMargin: 14; topMargin: 6; bottomMargin: 10
        clip: true
        spacing: 8
        model: Startup.items
        boundsBehavior: Flickable.StopAtBounds
        delegate: Card {
            id: row
            required property string key
            required property string name
            required property string path
            required property bool on
            required property bool busy
            width: ListView.view.width - 26
            height: 56
            padding: 0
            radius: 14
            hoverable: true
            opacity: on ? 1 : 0.7
            AppIcon { id: pic; size: 28; path: row.path; anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter } }
            Column {
                anchors { left: pic.right; leftMargin: 14; right: toggle.left; rightMargin: 18; verticalCenter: parent.verticalCenter }
                spacing: 1
                Label { width: parent.width; text: row.name; font.weight: Font.Medium }
                Label { width: parent.width; text: row.path; color: Theme.faint; font.pixelSize: 12; elide: Text.ElideMiddle }
            }
            NeonSwitch { id: toggle; anchors { right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter } checked: row.on; busy: row.busy; label: row.name; onToggled: (v) => Startup.set(row.key, v) }
        }
    }
    Empty { visible: list.count === 0; anchors.centerIn: parent; icon: "rocket"; text: Tr.s.start_empty }
}
