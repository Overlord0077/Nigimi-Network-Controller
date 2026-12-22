import QtQuick
import QtQuick.Window
import "components"

// Мини-панель поверх других окон. Крупно кадры игры, а без игры пинг.
// Тянется мышью, правый щелчок прячет. Во время игры мышь проходит сквозь неё.
Window {
    id: mini
    width: 408
    height: 84
    visible: false
    title: "Nigimi mini"
    color: "transparent"
    opacity: Settings.miniOpacity
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
    signal placed(int x, int y)

    readonly property color lamp: ({ "idle": Theme.accent, "game": Theme.ok, "mute": Theme.mute, "limit": Theme.limit })[App.stateName] || Theme.accent
    readonly property bool playing: Stats.fps >= 0
    readonly property bool both: Settings.stripFps === "both"
    readonly property real frames: Settings.stripFps === "screen" ? Stats.fpsScreen : Stats.fps
    readonly property color pingTone: Stats.ping < 0 ? Theme.faint : (Stats.ping < 60 ? Theme.ok : (Stats.ping < 120 ? Theme.warn : Theme.mute))
    readonly property color frameTone: Stats.fps >= 55 ? Theme.ok : (Stats.fps >= 30 ? Theme.warn : Theme.mute)
    readonly property var cells: ({
        "ping": { i: Stats.toServer ? "server" : "wifi", c: mini.pingTone, t: Fmt.ms(Stats.ping) + (Stats.ping >= 0 ? " " + Tr.s.u_ms : "") },
        "cpu": { i: "cpu", c: Theme.accent, t: Fmt.percent(Stats.cpu) },
        "gpu": { i: "gpu", c: Theme.accent2, t: Fmt.percent(Stats.gpu) + (Stats.gpuTemp > 0 ? " " + Math.round(Stats.gpuTemp) + "°" : "") },
        "ram": { i: "memory-stick", c: Stats.ram >= 90 ? Theme.mute : Theme.accent, t: Fmt.percent(Stats.ram) },
        "down": { i: "arrow-down", c: Theme.accent, t: Fmt.speed(Stats.down) },
        "up": { i: "arrow-up", c: Theme.accent2, t: Fmt.speed(Stats.up) },
        "loss": { i: "wifi-off", c: Stats.loss >= 1 ? Theme.mute : Theme.accent, t: Fmt.percent(Stats.loss) }
    })

    Item {
        anchors.fill: parent
        anchors.margins: 8
        NeonRect { anchors.fill: parent; radius: 16; stroke: 1.2; spread: 4; pad: 8; glow: 0.28; colorA: mini.lamp; colorB: Theme.lineHi; fillA: "#f20b0e18"; fillB: "#f2080a12" }
        Item {
            id: main
            anchors { left: parent.left; leftMargin: 16; verticalCenter: parent.verticalCenter }
            width: 96
            height: 50
            Heading { id: big; anchors { left: parent.left; top: parent.top } text: Fmt.ms(mini.playing ? mini.frames : Stats.ping); font.pixelSize: 27; font.weight: Font.Bold; color: mini.playing ? mini.frameTone : mini.pingTone }
            Label { anchors { left: big.right; leftMargin: 5; baseline: big.baseline } visible: mini.playing || Stats.ping >= 0; text: mini.playing ? "FPS" : Tr.s.u_ms; font.pixelSize: 11; color: Theme.dim }
            Row {
                anchors { left: parent.left; bottom: parent.bottom }
                spacing: 4
                Label { visible: !mini.playing; text: "± " + Fmt.ms(Stats.jitter); font.pixelSize: 11; color: Theme.dim }
                Icon { visible: mini.playing && mini.both; anchors.verticalCenter: parent.verticalCenter; name: "monitor"; size: 12; weight: 2.2; color: Theme.accent2 }
                Label { visible: mini.playing && mini.both; text: Fmt.ms(Stats.fpsScreen); font.pixelSize: 11; font.weight: Font.DemiBold; rightPadding: 6 }
                Label { visible: mini.playing; text: "1%"; font.pixelSize: 11; color: Theme.dim }
                Label { visible: mini.playing; text: Fmt.ms(Stats.fpsLow); font.pixelSize: 11; font.weight: Font.DemiBold }
            }
        }
        Rectangle { id: line; anchors { left: main.right; leftMargin: 10; verticalCenter: parent.verticalCenter } width: 1; height: 38; color: Theme.line }
        Grid {
            anchors { left: line.right; leftMargin: 14; verticalCenter: parent.verticalCenter }
            columns: 3
            columnSpacing: 8
            rowSpacing: 5
            Repeater {
                model: mini.playing ? ["ping", "gpu", "down", "cpu", "ram", "up"] : ["cpu", "gpu", "down", "ram", "loss", "up"]
                Row {
                    id: cell
                    required property string modelData
                    required property int index
                    readonly property var info: mini.cells[modelData]
                    width: [62, 76, 80][index % 3]
                    spacing: 6
                    Icon { anchors.verticalCenter: parent.verticalCenter; name: cell.info.i; size: 14; weight: 2.2; color: cell.info.c }
                    Label { anchors.verticalCenter: parent.verticalCenter; text: cell.info.t; font.pixelSize: 12; font.weight: Font.Medium }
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
