import QtQuick

// Подсказка рядом с элементом.
Item {
    id: root
    property string text: ""
    property bool shown: false
    property bool below: false
    z: 100
    anchors.fill: parent
    visible: opacity > 0
    opacity: 0
    states: State { name: "on"; when: root.shown && root.text !== ""; PropertyChanges { target: root; opacity: 1 } }
    transitions: Transition { to: "on"; SequentialAnimation { PauseAnimation { duration: 450 } NumberAnimation { property: "opacity"; duration: 140 } } }
    Rectangle {
        id: bubble
        width: label.implicitWidth + 20
        height: 28
        radius: 8
        y: root.below ? root.height + 6 : -height - 6
        x: {
            var wanted = (root.width - width) / 2
            var win = root.Window.window
            if (!win || !root.shown) return wanted  // до показа элемент ещё могли передвинуть
            var left = root.mapToItem(null, wanted, 0).x
            return wanted - Math.max(0, left + width - win.width + 10) + Math.max(0, 10 - left)
        }
        color: Theme.panel
        border.width: 1
        border.color: Theme.lineHi
        Label { id: label; anchors.centerIn: parent; text: root.text; font.pixelSize: 12; color: Theme.text }
    }
}
