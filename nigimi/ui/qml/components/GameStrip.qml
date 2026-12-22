import QtQuick

// Цифры поверх игры: одна строка или столбик. sample: показать пример, пока игра не запущена.
Item {
    id: root
    property bool sample: false
    property real zoom: Settings.stripScale
    readonly property bool column: Settings.stripColumn
    readonly property real back: Settings.stripBack
    readonly property color lamp: Game.active ? Theme.ok : Theme.accent
    readonly property var demo: ({ fps: 143, fpsScreen: 60, fpsLow: 97, screenHertz: 60, ping: 28, loss: 0, toServer: true, gpu: 98,
                                   gpuTemp: 74, gpuUsed: 5.1, gpuTotal: 6, cpu: 61, ram: 78, down: 184000, up: 41000 })
    readonly property var s: sample && Stats.fps < 0 ? demo : Stats

    implicitWidth: flow.implicitWidth + 20 * zoom
    implicitHeight: flow.implicitHeight + (column ? 14 : 8) * zoom

    function number(v) { return v < 0 ? "–" : String(Math.round(v)) }
    function grade(v, warn, bad) { return v >= bad ? Theme.mute : (v >= warn ? Theme.warn : Theme.text) }
    function icon(key) {
        return { "ping": s.toServer ? "server" : "wifi", "gpu": "gpu", "vram": "layers", "cpu": "cpu", "ram": "memory-stick",
                 "net": "arrow-down", "clock": "clock" }[key] || ""
    }
    function value(key) {
        switch (key) {
        case "fps": return number(Settings.stripFps === "screen" ? s.fpsScreen : s.fps)
        case "low": return number(s.fpsLow)
        case "ping": return number(s.ping) + (s.loss >= 1 ? " · " + Math.round(s.loss) + "%" : "")
        case "gpu": return Fmt.percent(s.gpu) + (s.gpuTemp > 0 ? " " + Math.round(s.gpuTemp) + "°" : "")
        case "vram": return s.gpuTotal > 0 ? Fmt.num(s.gpuUsed, 1) : "–"
        case "cpu": return Fmt.percent(s.cpu)
        case "ram": return Fmt.percent(s.ram)
        case "net": return Fmt.speed(s.down)
        case "clock": return s.cpu < -1 ? "" : Qt.formatTime(new Date(), "HH:mm")  // вместе с остальными цифрами, раз в секунду
        }
        return ""
    }
    function unit(key) {
        return { "fps": "FPS", "low": "1%", "ping": Tr.s.u_ms, "vram": Tr.s.u_gb }[key] || ""
    }
    function tone(key) {
        switch (key) {
        case "fps": return s.fps < 0 ? Theme.dim : (s.fps >= 55 ? Theme.ok : (s.fps >= 30 ? Theme.warn : Theme.mute))
        case "ping": return s.ping < 0 || s.loss >= 5 ? Theme.mute : (s.loss >= 1 ? Theme.warn : grade(s.ping, 80, 140))
        case "gpu": return s.gpuTemp >= 87 ? Theme.mute : (s.gpuTemp >= 83 ? Theme.warn : Theme.text)
        case "vram": return s.gpuTotal > 0 ? grade(100 * s.gpuUsed / s.gpuTotal, 90, 96) : Theme.dim
        case "cpu": return grade(s.cpu, 85, 95)
        case "ram": return grade(s.ram, 88, 94)
        }
        return Theme.text
    }
    function room(key) {  // место под самое длинное число вместе со значком, чтобы полоска не дёргалась
        return ({ "fps": Settings.stripFps === "both" ? 104 : 58, "low": 45, "ping": s.loss >= 1 ? 98 : 64, "gpu": 84, "vram": 64,
                  "cpu": 54, "ram": 54, "net": 88, "clock": 56 })[key] || 0
    }

    Rectangle {
        anchors.fill: parent
        radius: 8 * root.zoom
        color: Qt.rgba(0.02, 0.025, 0.045, root.back)
        border.width: root.back > 0.05 ? 1 : 0
        border.color: Theme.alpha(root.lamp, 0.45 * Math.min(1, root.back * 1.4))
        Rectangle {
            anchors { left: parent.left; verticalCenter: parent.verticalCenter; leftMargin: 4 * root.zoom }
            width: 3 * root.zoom
            height: parent.height - 12 * root.zoom
            radius: width / 2
            color: root.lamp
        }
    }
    Grid {
        id: flow
        anchors { left: parent.left; leftMargin: 13 * root.zoom; verticalCenter: parent.verticalCenter }
        columns: root.column ? 1 : 99
        columnSpacing: 14 * root.zoom
        rowSpacing: 4 * root.zoom
        verticalItemAlignment: Grid.AlignVCenter
        Repeater {
            model: Settings.stripItems
            Row {
                id: cell
                required property string modelData
                readonly property bool main: modelData === "fps"
                width: Math.max(implicitWidth, root.room(modelData) * root.zoom)
                spacing: 5 * root.zoom
                Icon {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: root.icon(cell.modelData) !== ""
                    name: root.icon(cell.modelData) || "circle"
                    size: 13 * root.zoom
                    weight: 2.4
                    color: Theme.mix(Theme.accent, Qt.color("#ffffff"), 0.35)
                }
                Label {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: cell.modelData === "low"
                    text: "1%"
                    font.pixelSize: 10.5 * root.zoom
                    font.weight: Font.DemiBold
                    color: Theme.dim
                    style: Text.Outline
                    styleColor: "#b0000000"
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.value(cell.modelData)
                    font.family: Theme.display
                    font.weight: Font.Bold
                    font.pixelSize: (cell.main ? 18 : 13) * root.zoom
                    color: root.tone(cell.modelData)
                    style: Text.Outline
                    styleColor: "#c0000000"
                    textFormat: Text.PlainText
                }
                Label {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: text !== "" && cell.modelData !== "low"
                    text: root.unit(cell.modelData)
                    font.pixelSize: 10.5 * root.zoom
                    font.weight: Font.DemiBold
                    color: Theme.dim
                    style: Text.Outline
                    styleColor: "#b0000000"
                }
                // сколько кадров успевает показать монитор
                Icon {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: cell.main && Settings.stripFps === "both"
                    name: "monitor"
                    size: 13 * root.zoom
                    weight: 2.4
                    color: Theme.mix(Theme.accent2, Qt.color("#ffffff"), 0.35)
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: cell.main && Settings.stripFps === "both"
                    text: root.number(root.s.fpsScreen)
                    font.family: Theme.display
                    font.weight: Font.Bold
                    font.pixelSize: 13 * root.zoom
                    color: Theme.text
                    style: Text.Outline
                    styleColor: "#c0000000"
                    textFormat: Text.PlainText
                }
            }
        }
    }
}
