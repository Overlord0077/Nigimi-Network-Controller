pragma Singleton
import QtQuick

// Все цвета и размеры в одном месте. Меняется тема, меняется всё окно.
QtObject {
    id: t
    property string name: typeof Settings !== "undefined" ? Settings.theme : "arcane"
    property bool motion: typeof Settings !== "undefined" ? Settings.animations : true

    readonly property var palettes: ({
        "arcane":  { a: "#1fe0ff", b: "#8b5cff", bg: "#06070d" },
        "tomb":    { a: "#ffc24a", b: "#9a4dff", bg: "#08070c" },
        "sakura":  { a: "#ff7ac8", b: "#a98bff", bg: "#0a070c" },
        "emerald": { a: "#2bffa6", b: "#17b8ff", bg: "#050a0b" },
        "crimson": { a: "#ff4458", b: "#ff8a3d", bg: "#0b0607" }
    })
    readonly property var p: palettes[name] !== undefined ? palettes[name] : palettes["arcane"]

    readonly property color accent: p.a
    readonly property color accent2: p.b
    readonly property color bg: p.bg

    // смысловые цвета от темы не зависят: заглушено, лимит и норма всегда узнаются сразу
    readonly property color ok: "#35ffa4"
    readonly property color mute: "#ff2f8e"
    readonly property color limit: "#a56bff"
    readonly property color warn: "#ffc24b"

    readonly property color surface: "#b40e111c"
    readonly property color surfaceSolid: "#10131e"
    readonly property color surfaceHi: "#c8181d2d"
    readonly property color well: "#8c070910"
    readonly property color line: "#26304a"
    readonly property color lineHi: "#3a4768"
    readonly property color text: "#edf2ff"
    readonly property color dim: "#9aa5c4"
    readonly property color faint: "#66708f"

    readonly property string display: "Tektur"
    readonly property string body: "Onest"

    readonly property int radius: 16
    readonly property int radiusS: 10
    readonly property int gap: 16

    function alpha(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }
    function mix(c1, c2, k) {
        return Qt.rgba(c1.r + (c2.r - c1.r) * k, c1.g + (c2.g - c1.g) * k, c1.b + (c2.b - c1.b) * k, 1)
    }
}
