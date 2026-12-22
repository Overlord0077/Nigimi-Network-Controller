import QtQuick

// Иконка в мягко светящемся квадрате.
Rectangle {
    id: root
    property string icon: ""
    property color tone: Theme.accent
    property real size: 38
    property bool lit: true
    width: size
    height: size
    radius: size * 0.3
    color: Theme.alpha(lit ? tone : Theme.lineHi, lit ? 0.13 : 0.18)
    border.width: 1
    border.color: Theme.alpha(lit ? tone : Theme.lineHi, lit ? 0.42 : 0.6)
    Behavior on color { ColorAnimation { duration: 180 } }
    Icon {
        anchors.centerIn: parent
        name: root.icon
        size: root.size * 0.5
        weight: 2
        color: root.lit ? root.tone : Theme.dim
    }
}
