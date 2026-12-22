import QtQuick

// Светящаяся рамка. Сама занимает размер элемента, а ореол рисует за его пределами.
Item {
    id: root
    property real radius: Theme.radius
    property real stroke: 1.2
    property real glow: 0.0
    property real spread: 12
    property real inner: 0.0
    property real sweep: 0.0
    property real lineAlpha: 1.0
    property color colorA: Theme.accent
    property color colorB: Theme.accent2
    property color fillA: Theme.surface
    property color fillB: fillA
    property real pad: Math.max(4, Math.ceil(spread * 3.2))
    property bool live: sweep > 0.001

    ShaderEffect {
        x: -root.pad
        y: -root.pad
        width: root.width + root.pad * 2
        height: root.height + root.pad * 2
        property real time: root.live ? Clock.time : 0
        property size size: Qt.size(width, height)
        property real pad: root.pad
        property real radius: root.radius
        property real stroke: root.stroke
        property real glow: root.glow
        property real spread: root.spread
        property real inner: root.inner
        property real sweep: root.sweep
        property real lineAlpha: root.lineAlpha
        property color colorA: root.colorA
        property color colorB: root.colorB
        property color fillA: root.fillA
        property color fillB: root.fillB
        fragmentShader: "../../shaders/neon.frag.qsb"
    }
}
