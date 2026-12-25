pragma Singleton
import QtQuick

// Все цвета и размеры в одном месте. Меняется тема, меняется всё окно.
// Сами цвета считает palette.py: у каждой темы свои фон, карточки, линии и буквы.
QtObject {
    id: t
    property string name: typeof Settings !== "undefined" ? Settings.theme : "arcane"
    property bool motion: typeof Settings !== "undefined" ? Settings.animations : true
    property string backdrop: typeof Settings !== "undefined" ? Settings.backdrop : "aurora"

    readonly property var names: ["arcane", "tomb", "sakura", "emerald", "crimson", "frost", "sunset", "toxic", "abyss", "pearl"]
    readonly property var backdrops: ["aurora", "stars", "rain", "petals", "embers", "grid", "waves", "runes"]
    readonly property var p: Palettes[name] || Palettes["arcane"]

    readonly property color accent: p.a        // главный: кнопки и выбранное
    readonly property color accentLow: p.low   // в него главный переходит на кнопках
    readonly property color accent2: p.b
    readonly property color spark: p.c         // спорит с первыми двумя, поэтому его мало
    readonly property color spark2: p.d
    readonly property color bg: p.bg
    readonly property color far: p.far         // дальний угол окна: другой оттенок, отсюда глубина

    // у чего какой цвет: в любой теме процессор, видеокарта и память разные и всегда одни и те же
    readonly property color cpu: p.data
    readonly property color gpu: accent2
    readonly property color ram: spark
    readonly property color down: p.data
    readonly property color up: spark

    // ряд похожих карточек или строк: цвета идут по кругу, чтобы глаз их различал
    readonly property var tones: [accent, accent2, spark, spark2]
    function turn(i) { return tones[i % 4] }

    // смысловые цвета: заглушено, лимит и норма узнаются в любой теме
    readonly property color ok: p.ok
    readonly property color fair: p.fair
    readonly property color warn: p.warn
    readonly property color mute: p.mute
    readonly property color limit: p.limit

    // баллы от 0 до 100: чем ниже, тем тревожнее. Меньше нуля: не узнали
    function grade(score) { return score < 0 ? faint : (score >= 75 ? ok : (score >= 55 ? fair : (score >= 35 ? warn : mute))) }
    // из Python цвет приходит именем, а какой он, решает тема
    function named(key) { return t[key] || accent }

    readonly property color surface: p.surface
    readonly property color surfaceSolid: p.surfaceSolid
    readonly property color surfaceHi: p.surfaceHi
    readonly property color panel: p.panel     // то, что всплывает над окном
    readonly property color veil: p.veil       // затемнение под вопросом
    readonly property color well: p.well
    readonly property color line: p.line
    readonly property color lineHi: p.lineHi
    readonly property color knob: p.knob
    readonly property color text: p.text
    readonly property color dim: p.dim
    readonly property color faint: p.faint
    readonly property color onAccent: p.onAccent

    readonly property string display: "Tektur"
    readonly property string body: "Onest"

    readonly property int radius: 16
    readonly property int radiusS: 10
    readonly property int gap: 16

    function alpha(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }
    function mix(c1, c2, k) {
        return Qt.rgba(c1.r + (c2.r - c1.r) * k, c1.g + (c2.g - c1.g) * k, c1.b + (c2.b - c1.b) * k, 1)
    }
    function light(c, k) { return mix(c, Qt.color("#ffffff"), k) }
}
