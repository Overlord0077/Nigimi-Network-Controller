import QtQuick

Item {
    id: root
    property real value: 0
    property color colorA: Theme.accent
    property color colorB: Theme.accent2
    property color track: Theme.alpha(Theme.line, 0.9)
    property real thickness: 6
    property real glow: 0.55
    property real shown: value
    Behavior on shown { NumberAnimation { duration: 700; easing.type: Easing.OutCubic } }

    ShaderEffect {
        anchors.fill: parent
        property real value: root.shown
        property size size: Qt.size(width, height)
        property real glow: root.glow
        property color colorA: root.colorA
        property color colorB: root.colorB
        property color track: root.track
        property real arcWidth: root.thickness
        fragmentShader: "../../shaders/arc.frag.qsb"
    }
}
