import QtQuick

// Цифры мини-панели: что показать, каким цветом и сколько места занять. Только настоящие, примеров здесь нет.
QtObject {
    readonly property bool counting: Stats.fps >= 0  // игра запущена, и её кадры считаются
    readonly property bool both: Settings.stripFps === "both"
    // вне игры считать нечего, поэтому главным числом становится то, сколько кадров показывает монитор
    readonly property bool ofScreen: !counting || Settings.stripFps === "screen"
    readonly property real onScreen: counting ? Stats.fpsScreen : (Stats.screenHertz > 0 ? Stats.screenHertz : -1)
    readonly property real frames: ofScreen ? onScreen : Stats.fps
    readonly property real beside: ofScreen ? Stats.fps : onScreen  // второе число, если показывать оба
    // значок того же цвета, что плитка на главной: процессор, видеокарту и память видно не читая
    readonly property var hues: ({ "cpu": Theme.cpu, "gpu": Theme.gpu, "vram": Theme.gpu, "ram": Theme.ram, "net": Theme.down, "up": Theme.up })
    function hue(key) { return Theme.light(hues[key] || Theme.accent, 0.25) }

    function grade(v, warn, bad) { return v >= bad ? Theme.mute : (v >= warn ? Theme.warn : Theme.text) }
    function icon(key) {
        return { "fps": ofScreen ? "monitor" : "gamepad-2", "beside": ofScreen ? "gamepad-2" : "monitor", "ping": Stats.toServer ? "server" : "wifi", "gpu": "gpu", "vram": "layers",
                 "cpu": "cpu", "ram": "memory-stick", "net": "arrow-down", "up": "arrow-up", "clock": "clock" }[key] || ""
    }
    function value(key) {
        switch (key) {
        case "fps": return Fmt.ms(frames)
        case "low": return Fmt.ms(Stats.fpsLow)
        case "ping": return Fmt.ms(Stats.ping) + (Stats.loss >= 1 ? " · " + Math.round(Stats.loss) + "%" : "")
        case "gpu": return Fmt.percent(Stats.gpu) + (Stats.gpuTemp > 0 ? " " + Math.round(Stats.gpuTemp) + "°" : "")
        case "vram": return Stats.gpuTotal > 0 ? Fmt.num(Stats.gpuUsed, 1) : "–"
        case "cpu": return Fmt.percent(Stats.cpu)
        case "ram": return Fmt.percent(Stats.ram)
        case "net": return Fmt.speed(Stats.down)
        case "up": return Fmt.speed(Stats.up)
        case "clock": return Stats.cpu < -1 ? "" : Qt.formatTime(new Date(), "HH:mm")  // вместе с остальными, раз в секунду
        }
        return ""
    }
    function unit(key) {
        return { "fps": "FPS", "ping": Stats.loss >= 1 ? "" : Tr.s.u_ms, "vram": Tr.s.u_gb }[key] || ""
    }
    function tone(key) {
        switch (key) {
        case "fps": return !counting ? Theme.text : (Stats.fps >= 55 ? Theme.ok : (Stats.fps >= 30 ? Theme.warn : Theme.mute))
        case "low": return counting ? Theme.text : Theme.dim
        case "ping": return Stats.ping < 0 || Stats.loss >= 5 ? Theme.mute : (Stats.loss >= 1 ? Theme.warn : grade(Stats.ping, 80, 140))
        case "gpu": return Stats.gpuTemp >= 87 ? Theme.mute : (Stats.gpuTemp >= 83 ? Theme.warn : Theme.text)
        case "vram": return Stats.gpuTotal > 0 ? grade(100 * Stats.gpuUsed / Stats.gpuTotal, 90, 96) : Theme.dim
        case "cpu": return grade(Stats.cpu, 85, 95)
        case "ram": return grade(Stats.ram, 88, 94)
        }
        return Theme.text
    }
    function room(key) {  // место под самое длинное число вместе со значком: панель не дёргается и в игре той же ширины, что на столе
        return ({ "fps": both ? 128 : 82, "low": 45, "ping": Stats.loss >= 1 ? 74 : 62, "gpu": Stats.gpuTemp > 0 ? 76 : 52,
                  "vram": 62, "cpu": 52, "ram": 52, "net": 84, "up": 84, "clock": 56 })[key] || 0
    }
}
