import QtQuick

// Что программа делает прямо сейчас. Тот же цвет, что у значка в трее.
Item {
    id: root
    readonly property color tone: ({ "idle": Theme.accent, "game": Theme.ok, "mute": Theme.mute, "limit": Theme.limit })[App.stateName] || Theme.accent
    implicitHeight: 62
    NeonRect {
        anchors.fill: parent
        radius: 14
        stroke: 1
        colorA: root.tone
        colorB: Theme.line
        lineAlpha: 0.7
        fillA: Theme.alpha(root.tone, 0.10)
        fillB: Theme.well
        glow: 0.10
    }
    Item {
        id: lamp
        anchors { left: parent.left; leftMargin: 16; verticalCenter: parent.verticalCenter }
        width: 10; height: 10
        Rectangle { anchors.centerIn: parent; width: 26; height: 26; radius: 13; color: root.tone; opacity: 0.10 + 0.08 * Math.sin(Clock.time * 2.4) }
        Rectangle { anchors.centerIn: parent; width: 16; height: 16; radius: 8; color: root.tone; opacity: 0.22 }
        Rectangle { anchors.fill: parent; radius: 5; color: Theme.mix(root.tone, Qt.color("#ffffff"), 0.35) }
    }
    Column {
        anchors { left: lamp.right; leftMargin: 14; right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
        spacing: 1
        Label { width: parent.width; text: App.stateTitle; strong: true; font.pixelSize: 13 }
        Label { width: parent.width; text: App.stateDetail; font.pixelSize: 12; color: Theme.dim }
    }
}
