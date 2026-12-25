import QtQuick

// Панель: тонкая линия, лёгкое свечение только там, где есть что показать.
Item {
    id: root
    default property alias content: body.data
    property real padding: 18
    property real radius: Theme.radius
    property real glow: 0
    property color tone: Theme.accent
    property color tone2: Theme.accent2
    property real wash: 0  // насколько карточка подкрашена своим цветом и без включения
    property bool active: false
    property bool hoverable: false
    readonly property bool hovered: hover.hovered

    NeonRect {
        anchors.fill: parent
        radius: root.radius
        stroke: 1
        colorA: root.active || (root.hoverable && root.hovered) ? root.tone : Theme.mix(Theme.lineHi, root.tone, root.wash)
        colorB: root.active || (root.hoverable && root.hovered) ? root.tone2 : Theme.mix(Theme.line, root.tone2, root.wash * 0.35)
        lineAlpha: root.active ? 0.95 : (root.hoverable && root.hovered ? 0.8 : 0.75)
        fillA: Theme.alpha(Theme.mix(Theme.surfaceHi, root.tone, root.active ? 0.13 : root.wash * 0.22), root.active ? 0.84 : Theme.surfaceHi.a)
        fillB: Theme.surface
        glow: root.active ? Math.max(root.glow, 0.34) : (root.hoverable && root.hovered ? 0.16 : root.glow)
        inner: root.active ? 0.14 : 0
        spread: 12
        Behavior on glow { NumberAnimation { duration: 200 } }
        Behavior on lineAlpha { NumberAnimation { duration: 160 } }
    }
    HoverHandler { id: hover; enabled: root.hoverable }
    Item {
        id: body
        anchors.fill: parent
        anchors.margins: root.padding
    }
}
