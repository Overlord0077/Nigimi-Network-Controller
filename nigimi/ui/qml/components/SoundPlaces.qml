import QtQuick
import QtQuick.Controls.Basic as C

// Откуда звуки: ненужную папку выключают одной кнопкой, и её звуки уходят из списка.
C.Popup {
    id: root
    width: 460
    padding: 16
    implicitHeight: contentItem.implicitHeight + 32
    background: NeonRect { radius: 16; spread: 10; stroke: 1.2; fillA: Theme.panel; glow: 0.35 }
    contentItem: Column {
        spacing: 10
        Label { width: parent.width; text: Tr.s.snd_places_text; color: Theme.dim; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.15 }
        ListView {
            id: list
            width: parent.width
            height: Math.min(contentHeight, 330)
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: root.visible ? Sounds.groups : []
            C.ScrollBar.vertical: ThinBar {}
            delegate: Item {
                id: row
                required property var modelData
                width: list.width - 12
                height: 48
                Rectangle { anchors { fill: parent; margins: 1 } radius: 10; color: Theme.alpha(Theme.accent, area.containsMouse ? 0.10 : 0) }
                MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { Sounds.openFolder(row.modelData.key); root.close() } }
                Icon { id: pic; anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter } name: row.modelData.game ? "gamepad-2" : "folder"; size: 17; color: row.modelData.wanted ? Theme.accent : Theme.faint }
                Column {
                    anchors { left: pic.right; leftMargin: 12; right: count.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
                    Label { width: parent.width; text: row.modelData.name; font.weight: Font.Medium; color: row.modelData.wanted ? Theme.text : Theme.dim }
                    Label { width: parent.width; text: row.modelData.path; color: Theme.faint; font.pixelSize: 11; elide: Text.ElideMiddle }
                }
                Label { id: count; anchors { right: keep.left; rightMargin: 12; verticalCenter: parent.verticalCenter } text: row.modelData.count; color: Theme.dim; font.pixelSize: 12 }
                NeonSwitch { id: keep; anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter } checked: row.modelData.wanted; label: row.modelData.name; onToggled: (v) => Sounds.want(row.modelData.key, v) }
                Tip { text: Tr.s.snd_place_open; shown: area.containsMouse; below: true }
            }
        }
    }
}
