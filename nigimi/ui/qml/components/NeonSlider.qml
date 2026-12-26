import QtQuick
import QtQuick.Controls.Basic as C

C.Slider {
    id: root
    property color tone: Theme.accent
    property real heard: -1  // от 0 до 1: что слышно прямо сейчас, бежит по полоске до ручки. Меньше нуля: не показывать
    implicitHeight: 30
    implicitWidth: 200
    background: Item {
        x: root.leftPadding
        y: root.topPadding + root.availableHeight / 2 - 3
        width: root.availableWidth
        height: 6
        Rectangle { anchors.fill: parent; radius: 3; color: Theme.well; border.width: 1; border.color: Theme.line }
        NeonRect {
            anchors.left: parent.left
            width: Math.max(6, root.position * parent.width)
            height: 6
            radius: 3
            spread: 6
            stroke: 0
            lineAlpha: 0
            colorA: root.tone
            colorB: root.tone
            fillA: root.tone
            fillB: root.tone
            glow: root.enabled && root.heard < 0 ? 0.55 : 0
            opacity: !root.enabled ? 0.35 : (root.heard < 0 ? 1 : 0.38)
        }
        Rectangle {
            visible: root.enabled && root.heard > 0
            anchors.left: parent.left
            width: Math.min(1, root.heard) * root.position * parent.width
            height: 6
            radius: 3
            color: root.tone
            Behavior on width { NumberAnimation { duration: 90 } }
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
