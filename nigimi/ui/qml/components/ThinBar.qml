import QtQuick
import QtQuick.Controls.Basic as C

C.ScrollBar {
    id: root
    width: 10
    padding: 2
    minimumSize: 0.08
    contentItem: Rectangle {
        implicitWidth: 6
        radius: 3
        color: root.pressed || root.hovered ? Theme.accent : Theme.lineHi
        opacity: root.size < 1 ? 1 : 0
        Behavior on color { ColorAnimation { duration: 150 } }
    }
    background: Item {}
}
