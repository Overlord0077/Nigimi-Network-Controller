import QtQuick
import QtQuick.Window
import "components"

// Полоска поверх игры. Мышь и клавиатура проходят сквозь неё, размер ровно по цифрам.
Window {
    width: Math.ceil(strip.implicitWidth)
    height: Math.ceil(strip.implicitHeight)
    visible: false
    title: "Nigimi strip"
    color: "transparent"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint
    GameStrip { id: strip; anchors.fill: parent }
}
