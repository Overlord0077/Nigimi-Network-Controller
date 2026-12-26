import QtQuick

// Круглая кнопка съёмки: круг начинает, квадрат останавливает.
FocusScope {
    id: root
    property bool on: false
    property bool busy: false
    property real size: 66
    readonly property color tone: on ? Theme.ok : Theme.mute
    signal clicked()
    width: size
    height: size
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: on ? Tr.s.vid_stop : Tr.s.vid_start
    Accessible.onPressAction: root.clicked()
    Keys.onReturnPressed: root.clicked()
    Keys.onSpacePressed: root.clicked()
    scale: area.pressed ? 0.95 : 1
    Behavior on scale { NumberAnimation { duration: 110; easing.type: Easing.OutCubic } }

    NeonRect {
        anchors.fill: parent
        radius: width / 2
        spread: 12
        stroke: root.activeFocus ? 3 : 2
        colorA: root.tone
        colorB: root.tone
        fillA: Theme.alpha(root.tone, area.containsMouse ? 0.22 : 0.10)
        glow: area.containsMouse ? 0.9 : (root.on ? 0.65 : 0.4)
        sweep: root.busy ? 1 : 0
        Behavior on glow { NumberAnimation { duration: 180 } }
    }
    Rectangle {
        anchors.centerIn: parent
        width: root.size * (root.on ? 0.34 : 0.5)
        height: width
        radius: root.on ? 5 : width / 2
        color: root.tone
        opacity: root.busy ? 0.45 : 1
        Behavior on width { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
        Behavior on radius { NumberAnimation { duration: 180 } }
    }
    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.clicked() }
    Tip { text: root.on ? Tr.s.vid_stop : Tr.s.vid_start; shown: area.containsMouse }
}
