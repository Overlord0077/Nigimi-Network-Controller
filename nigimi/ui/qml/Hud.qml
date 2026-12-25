import QtQuick
import QtQuick.Window
import "components"

// Короткая надпись поверх экрана после горячей клавиши.
Window {
    id: hud
    width: row.implicitWidth + 84
    height: 88
    visible: false
    title: "Nigimi hud"
    color: "transparent"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint
    property string icon: "power"
    property string text: ""
    property color tone: Theme.accent

    function say(icon_, text_, tone_) {
        icon = icon_; text = text_; tone = Theme.named(tone_)
        body.opacity = 0
        visible = true
        play.restart()
    }
    SequentialAnimation {
        id: play
        NumberAnimation { target: body; property: "opacity"; to: 1; duration: 140 }
        PauseAnimation { duration: Math.max(1500, 70 * hud.text.length) }
        NumberAnimation { target: body; property: "opacity"; to: 0; duration: 320 }
        ScriptAction { script: hud.visible = false }
    }
    Item {
        id: body
        anchors { fill: parent; margins: 18 }
        NeonRect { anchors.fill: parent; radius: height / 2; spread: 6; pad: 18; stroke: 1.5; glow: 0.7; colorA: hud.tone; colorB: hud.tone; fillA: Theme.panel }
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 12
            Icon { anchors.verticalCenter: parent.verticalCenter; name: hud.icon; size: 22; weight: 2; color: hud.tone }
            Label { anchors.verticalCenter: parent.verticalCenter; text: hud.text; font.pixelSize: 16; strong: true }
        }
    }
}
