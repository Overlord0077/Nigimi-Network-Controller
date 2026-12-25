import QtQuick
import QtQuick.Controls.Basic as C

C.Slider {
    id: root
    property color tone: Theme.accent
    implicitHeight: 30
    implicitWidth: 200
    background: Item {
        x: root.leftPadding
        y: root.topPadding + root.availableHeight / 2 - 3
        width: root.availableWidth
        height: 6
        Rectangle { anchors.fill: parent; radius: 3; color: Theme.well; border.width: 1; border.color: Theme.line }
        NeonRect {
            width: Math.max(6, root.visualPosition * parent.width)
            height: 6
            radius: 3
            spread: 6
            stroke: 0
            lineAlpha: 0
            colorA: root.tone
            colorB: root.tone
            fillA: root.tone
            fillB: root.tone
            glow: root.enabled ? 0.55 : 0
            opacity: root.enabled ? 1 : 0.35
        }
    }
    handle: NeonRect {
        x: root.leftPadding + root.visualPosition * (root.availableWidth - width)
        y: root.topPadding + root.availableHeight / 2 - height / 2
        width: 20; height: 20; radius: 10
        spread: 8
        stroke: root.activeFocus ? 3 : 2
        colorA: root.tone
        colorB: root.tone
        fillA: root.pressed ? root.tone : Theme.text
        glow: root.pressed || root.hovered ? 0.9 : 0.45
        opacity: root.enabled ? 1 : 0.4
    }
}
