import QtQuick

// Часть нарисованного компьютера: светится цветом своей оценки, по щелчку рассказывает о себе.
Item {
    id: root
    required property string key
    property var scene
    property real radius: 6
    property bool pill: true
    property real pillX: (width - badge.width) / 2
    property real pillY: (height - badge.height) / 2
    readonly property int score: scene.scores[key] === undefined ? -1 : scene.scores[key]
    readonly property bool busy: scene.scanning && scene.stage === key  // её сейчас осматривают
    readonly property bool lit: scene.picked === key && !scene.scanning
    readonly property color tone: scene.live ? Theme.grade(score) : Theme.accent
    default property alias content: inside.data

    NeonRect {
        anchors.fill: parent
        radius: root.radius
        stroke: root.lit ? 2 : 1.2
        colorA: root.tone
        colorB: root.tone
        lineAlpha: root.lit || root.busy ? 1 : (area.containsMouse ? 0.95 : 0.62)
        fillA: Theme.alpha(root.tone, root.lit ? 0.20 : (area.containsMouse ? 0.15 : 0.07))
        glow: root.lit ? 0.62 : (root.busy ? 0.45 + 0.25 * Math.sin(Clock.time * 7) : (area.containsMouse ? 0.35 : 0.10))
        inner: root.lit ? 0.22 : 0.06
        spread: 8
        Behavior on glow { enabled: !root.busy; NumberAnimation { duration: 180 } }
    }
    Item { id: inside; anchors.fill: parent }
    Rectangle {
        id: badge
        visible: root.pill && root.scene.live
        x: root.pillX
        y: root.pillY
        width: Math.max(26, number.implicitWidth + 10)
        height: 18
        radius: 9
        color: Theme.alpha(Theme.panel, 0.9)
        border.width: 1
        border.color: Theme.alpha(root.tone, 0.8)
        Heading { id: number; anchors.centerIn: parent; text: root.score < 0 ? "?" : root.score; font.pixelSize: 12; color: root.tone }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        enabled: root.scene.live
        hoverEnabled: enabled
        cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: root.scene.chosen(root.key)
    }
}
