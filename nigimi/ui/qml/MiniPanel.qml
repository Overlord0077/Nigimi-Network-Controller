import QtQuick
import QtQuick.Window
import "components"

// Мини-панель поверх других окон. Тянется мышью, правый щелчок прячет.
Window {
    id: mini
    width: 316
    height: 84
    visible: false
    title: "Nigimi mini"
    color: "transparent"
    opacity: Settings.miniOpacity
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
    signal placed(int x, int y)

    readonly property color lamp: ({ "idle": Theme.accent, "game": Theme.ok, "mute": Theme.mute, "limit": Theme.limit })[App.stateName] || Theme.accent
    readonly property color pingTone: Stats.ping < 0 ? Theme.faint : (Stats.ping < 60 ? Theme.ok : (Stats.ping < 120 ? Theme.warn : Theme.mute))

    Item {
        anchors.fill: parent
        anchors.margins: 8
        NeonRect { anchors.fill: parent; radius: 16; stroke: 1.2; spread: 4; pad: 8; glow: 0.28; colorA: mini.lamp; colorB: Theme.lineHi; fillA: "#f20b0e18"; fillB: "#f2080a12" }
        Row {
            anchors { fill: parent; leftMargin: 16; rightMargin: 14 }
            spacing: 16
            Column {
                anchors.verticalCenter: parent.verticalCenter
                width: 74
                spacing: -1
                Row {
                    spacing: 4
                    Heading { id: big; text: Fmt.ms(Stats.ping); font.pixelSize: 27; font.weight: Font.Bold; color: mini.pingTone }
                    Label { anchors.baseline: big.baseline; visible: Stats.ping >= 0; text: Tr.s.u_ms; font.pixelSize: 11; color: Theme.dim }
                }
                Label { width: parent.width; text: "± " + Fmt.ms(Stats.jitter); font.pixelSize: 11; color: Theme.dim }
            }
            Rectangle { width: 1; height: 38; anchors.verticalCenter: parent.verticalCenter; color: Theme.line }
            Grid {
                anchors.verticalCenter: parent.verticalCenter
                columns: 2
                columnSpacing: 16
                rowSpacing: 5
                Repeater {
                    model: [
                        { i: "cpu", c: Theme.accent, t: Math.round(Stats.cpu) + "%" },
                        { i: "arrow-down", c: Theme.accent, t: Fmt.speed(Stats.down) },
                        { i: "gpu", c: Theme.accent2, t: Stats.gpu < 0 ? "–" : Math.round(Stats.gpu) + "%" + (Stats.gpuTemp > 0 ? " " + Math.round(Stats.gpuTemp) + "°" : "") },
                        { i: "arrow-up", c: Theme.accent2, t: Fmt.speed(Stats.up) }
                    ]
                    Row {
                        required property var modelData
                        width: 76
                        spacing: 6
                        Icon { anchors.verticalCenter: parent.verticalCenter; name: modelData.i; size: 14; weight: 2.2; color: modelData.c }
                        Label { anchors.verticalCenter: parent.verticalCenter; text: modelData.t; font.pixelSize: 12; font.weight: Font.Medium }
                    }
                }
            }
        }
        Rectangle { anchors { right: parent.right; top: parent.top; margins: 9 } width: 7; height: 7; radius: 4; color: mini.lamp }
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            property point grab
            onPressed: (e) => grab = Qt.point(e.x, e.y)
            onPositionChanged: (e) => { if (e.buttons & Qt.LeftButton) { mini.x += e.x - grab.x; mini.y += e.y - grab.y } }
            onReleased: (e) => { if (e.button === Qt.LeftButton) mini.placed(mini.x, mini.y) }
            onClicked: (e) => { if (e.button === Qt.RightButton) App.toggleMini() }
            onDoubleClicked: App.show()
        }
    }
}
