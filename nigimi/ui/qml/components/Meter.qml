import QtQuick

// Тонкая светящаяся полоса: ход дела или сколько занято.
Rectangle {
    id: root
    property real value: 0
    property color tone: Theme.accent
    property color tone2: tone === Theme.accent ? Theme.accentLow : tone
    property int pace: 500  // за сколько миллисекунд полоска доезжает до нового места
    implicitHeight: 6
    radius: height / 2
    color: Theme.well
    border.width: 1
    border.color: Theme.line
    NeonRect {
        visible: root.value > 0
        width: Math.max(root.height, root.width * Math.min(1, root.value))
        height: root.height
        radius: root.radius
        stroke: 0; lineAlpha: 0; spread: 6; glow: 0.5
        colorA: root.tone; colorB: root.tone2; fillA: root.tone; fillB: root.tone2
        Behavior on width { NumberAnimation { duration: root.pace; easing.type: Easing.OutCubic } }
    }
}
