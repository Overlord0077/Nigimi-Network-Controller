import QtQuick
import QtQuick.Window
import "components"

// Меню звуков поверх игры: выбирают цифрой, мышь остаётся у игры.
Window {
    id: menu
    width: 400
    height: body.implicitHeight + 76
    visible: false
    title: "Nigimi sounds"
    color: "transparent"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint

    Item {
        anchors { fill: parent; margins: 18 }
        LayoutMirroring.enabled: Tr.rtl
        LayoutMirroring.childrenInherit: true
        NeonRect { anchors.fill: parent; radius: 18; spread: 6; pad: 18; stroke: 1.4; glow: 0.55; fillA: "#f20b0e18" }
        Column {
            id: body
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 20 }
            spacing: 4
            Item {
                width: parent.width
                height: 30
                Icon { id: pic; anchors { left: parent.left; verticalCenter: parent.verticalCenter } name: "music"; size: 18; weight: 2; color: Theme.accent }
                Label { anchors { left: pic.right; leftMargin: 10; verticalCenter: parent.verticalCenter } text: Tr.s.nav_sounds; strong: true; font.pixelSize: 15 }
                Label { anchors { right: parent.right; verticalCenter: parent.verticalCenter } text: "0  " + (Sounds.menuMore ? Tr.s.snd_menu_next : Tr.s.snd_menu_close); color: Theme.dim; font.pixelSize: 12 }
            }
            Repeater {
                model: Sounds.menuRows
                Item {
                    id: row
                    required property var modelData
                    width: body.width
                    height: 32
                    Rectangle {
                        id: digit
                        anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                        width: 26; height: 26; radius: 7
                        color: Theme.alpha(Theme.accent, 0.14)
                        border.width: 1
                        border.color: Theme.alpha(Theme.accent, 0.5)
                        Heading { anchors.centerIn: parent; text: row.modelData.digit; font.pixelSize: 14; color: Theme.accent }
                    }
                    Label { anchors { left: digit.right; leftMargin: 12; right: time.left; rightMargin: 10; verticalCenter: parent.verticalCenter } text: row.modelData.name; font.pixelSize: 14 }
                    Label { id: time; anchors { right: parent.right; verticalCenter: parent.verticalCenter } text: Fmt.clock(row.modelData.length); color: Theme.faint; font.pixelSize: 12 }
                }
            }
        }
    }
}
