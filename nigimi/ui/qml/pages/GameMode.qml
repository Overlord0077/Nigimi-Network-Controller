import QtQuick
import "../components"

// Игровой режим: что он делает и честный замер, есть ли толк.
Item {
    id: page
    readonly property int gap: Theme.gap

    // --- шаги ---------------------------------------------------------------------------
    Card {
        id: steps
        anchors.left: parent.left
        width: Math.round((page.width - page.gap) * 0.53)
        height: page.height - last.height - page.gap
        active: Game.active
        tone: Theme.ok
        tone2: Theme.accent
        padding: 20

        Item {
            id: stepsHead
            width: parent.width
            height: 28
            Label { anchors { left: parent.left; right: auto.left; rightMargin: 12; verticalCenter: parent.verticalCenter } text: Tr.s.game_does; strong: true; font.pixelSize: 16 }
            Row {
                id: auto
                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                spacing: 10
                Label { anchors.verticalCenter: parent.verticalCenter; text: Tr.s.game_auto; color: Theme.dim; font.pixelSize: 12 }
                NeonSwitch { anchors.verticalCenter: parent.verticalCenter; checked: Settings.gameAuto; label: Tr.s.game_auto; onToggled: (v) => Settings.set("game_auto", v) }
            }
        }
        Column {
            id: rows
            anchors { left: parent.left; right: parent.right; top: stepsHead.bottom; topMargin: 6; bottom: parent.bottom; bottomMargin: -6 }
            Repeater {
                model: Game.steps
                OptionRow {
                    id: step
                    required property string key
                    required property string icon_
                    required property bool on
                    required property string state_
                    required property string detail
                    required property int index
                    height: rows.height / Game.steps.count
                    icon: icon_
                    divider: index < Game.steps.count - 1
                    lit: on
                    tone: !Game.active ? Theme.turn(index) : (state_ === "fail" ? Theme.mute : (state_ === "ok" ? Theme.ok : Theme.accent))
                    title: Tr.s["step_" + key]
                    text: Game.active && detail !== "" ? detail : Tr.s["step_" + key + "_text"]
                    Icon {
                        visible: Game.active && step.on && (step.state_ === "ok" || step.state_ === "fail")
                        anchors.verticalCenter: parent.verticalCenter
                        name: step.state_ === "ok" ? "circle-check" : "circle-x"
                        size: 18
                        color: step.state_ === "ok" ? Theme.ok : Theme.mute
                    }
                    NeonSwitch { anchors.verticalCenter: parent.verticalCenter; checked: step.on; label: step.title; onToggled: (v) => Game.setStep(step.key, v) }
                }
            }
        }
    }

    // --- замер ----------------------------------------------------------------------------
    Card {
        id: bench
        anchors.right: parent.right
        width: page.width - steps.width - page.gap
        height: steps.height
        padding: 20
        readonly property var r: Game.benchResult
        readonly property bool done: Game.benchState === "done"
        readonly property bool going: Game.benchState === "running"

        Label { id: benchHead; anchors.left: parent.left; height: 28; text: Tr.s.bench_title; strong: true; font.pixelSize: 16 }

        Column {
            visible: !bench.done && !bench.going
            anchors { left: parent.left; right: parent.right; top: benchHead.bottom; topMargin: 14 }
            spacing: 14
            Label { width: parent.width; text: Tr.s.bench_text; color: Theme.dim; font.pixelSize: 13; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.25 }
            Repeater {
                model: ["bench_s1", "bench_s2", "bench_s3"]
                Row {
                    required property string modelData
                    required property int index
                    width: parent.width
                    spacing: 12
                    Rectangle {
                        width: 24; height: 24; radius: 12
                        color: Theme.alpha(Theme.accent, 0.13); border.width: 1; border.color: Theme.alpha(Theme.accent, 0.45)
                        Heading { anchors.centerIn: parent; text: index + 1; font.pixelSize: 12; color: Theme.accent }
                    }
                    Label { anchors.verticalCenter: parent.verticalCenter; width: bench.width - 80; text: Tr.s[modelData]; font.pixelSize: 13; wrapMode: Text.WordWrap }
                }
            }
        }

        Item {
            visible: bench.going
            anchors { left: parent.left; right: parent.right; top: benchHead.bottom; bottom: benchFoot.top }
            Gauge {
                id: dial
                anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 10 }
                width: 150; height: 150
                thickness: 8
                value: Game.benchProgress
                Heading { anchors.centerIn: parent; text: Math.round(Game.benchProgress * 100) + "%"; font.pixelSize: 28 }
            }
            Label { anchors { top: dial.bottom; topMargin: 8; horizontalCenter: parent.horizontalCenter } text: Game.benchText; color: Theme.dim; font.pixelSize: 13 }
        }

        Column {
            visible: bench.done
            anchors { left: parent.left; right: parent.right; top: benchHead.bottom; topMargin: 8 }
            spacing: 10
            Row {
                width: parent.width
                spacing: 12
                Icon {
                    anchors.verticalCenter: parent.verticalCenter
                    size: 22
                    name: bench.r.verdict === "better" ? "trending-up" : (bench.r.verdict === "worse" ? "triangle-alert" : "git-compare-arrows")
                    color: verdict.color
                }
                Heading {
                    id: verdict
                    width: bench.width - 80
                    wrapMode: Text.WordWrap
                    font.pixelSize: 17
                    color: bench.r.verdict === "better" ? Theme.ok : (bench.r.verdict === "worse" ? Theme.warn : Theme.text)
                    text: bench.r.verdict === undefined ? "" : Tr.f("bench_" + bench.r.verdict, { v: Fmt.num(Math.abs(bench.r.gain || 0), 0) })
                }
            }
            Grid {
                id: table
                columns: 3
                rowSpacing: 7
                readonly property real c1: bench.width - 40 - c2 * 2
                readonly property real c2: 88
                Repeater {
                    model: {
                        var r = bench.r
                        if (!r || !r.off) return []
                        var show = function (v, d, u) { return v < 0 || (u === "fps" && v <= 0) ? "–" : Fmt.num(v, d) }
                        return ["", Tr.s.bench_col_off, Tr.s.bench_col_on,
                                Tr.s.bench_fps, show(r.off.fps, 0, "fps"), show(r.on.fps, 0, "fps"),
                                Tr.s.bench_low, show(r.off.low, 0, "fps"), show(r.on.low, 0, "fps"),
                                Tr.s.bench_ping, show(r.off.ping, 0), show(r.on.ping, 0),
                                Tr.s.bench_jitter, show(r.off.jitter, 1), show(r.on.jitter, 1)]
                    }
                    Label {
                        required property string modelData
                        required property int index
                        width: index % 3 === 0 ? table.c1 : table.c2
                        height: 22
                        horizontalAlignment: index % 3 === 0 ? Text.AlignLeft : Text.AlignRight
                        text: modelData
                        font.pixelSize: index < 3 || index % 3 === 0 ? 13 : 16
                        font.family: index < 3 || index % 3 === 0 ? Theme.body : Theme.display
                        color: index < 3 || index % 3 === 0 ? Theme.dim : (index % 3 === 2 ? Theme.accent : Theme.text)
                    }
                }
            }
            Label { width: parent.width; text: Tr.f("bench_noise", { v: Fmt.num(bench.r.noise || 0, 0) }); visible: !!bench.r.frames; color: Theme.faint; font.pixelSize: 12; wrapMode: Text.WordWrap }
        }

        Item {
            id: benchFoot
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: 42
            Label {
                anchors { left: parent.left; right: go.left; rightMargin: 14; verticalCenter: parent.verticalCenter }
                visible: !bench.going
                text: Game.gameName !== "" ? Tr.f("bench_ready", { name: Game.gameName }) : Tr.s.bench_need
                color: Game.gameName !== "" ? Theme.ok : Theme.faint
                font.pixelSize: 12
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
            }
            NeonButton {
                id: go
                anchors.right: parent.right
                icon: bench.going ? "x" : "timer"
                tone: bench.going ? Theme.mute : Theme.accent
                enabled: bench.going || Game.gameName !== ""
                text: bench.going ? Tr.s.cancel : (bench.done ? Tr.s.bench_again : Tr.s.bench_start)
                onClicked: bench.going ? Game.cancelBench() : Game.startBench()
            }
        }
    }

    // --- прошлая игра ----------------------------------------------------------------------
    Card {
        id: last
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: 84
        readonly property var s: Lag.last
        readonly property bool known: s.name !== undefined
        IconBox { id: badge; anchors { left: parent.left; verticalCenter: parent.verticalCenter } icon: Lag.playing ? "activity" : "chart-no-axes-combined"; size: 44; tone: Lag.playing ? Theme.ok : Theme.accent }
        Column {
            anchors { left: badge.right; leftMargin: 16; right: figures.left; rightMargin: 16; verticalCenter: parent.verticalCenter }
            spacing: 3
            Label { width: parent.width; strong: true; font.pixelSize: 15; text: Lag.playing ? Tr.f("lag_now", { name: Game.gameName }) : (last.known ? Tr.f("lag_last", { name: last.s.name }) : Tr.s.lag_none) }
            Label {
                width: parent.width; color: Theme.dim; font.pixelSize: 12; wrapMode: Text.WordWrap; maximumLineCount: 2
                text: Lag.playing ? Tr.f("lag_now_text", { key: Settings.hotkeyLag || "–" }) : (last.known ? (last.s.why ? Tr.f("lag_session_why", { why: last.s.why }) : Tr.s.lag_smooth) : Tr.s.lag_none_text)
            }
        }
        Row {
            id: figures
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            spacing: 22
            Repeater {
                model: Lag.playing ? [["FPS", Stats.fps < 0 ? "–" : Math.round(Stats.fps)], [Tr.s.strip_item_low, Stats.fpsLow < 0 ? "–" : Math.round(Stats.fpsLow)]]
                     : (last.known ? [["FPS", Math.round(last.s.fps) || "–"], [Tr.s.strip_item_low, Math.round(last.s.low) || "–"], [Tr.s.lag_freezes, last.s.freezes]] : [])
                Column {
                    required property var modelData
                    anchors.verticalCenter: parent.verticalCenter
                    Heading { anchors.horizontalCenter: parent.horizontalCenter; text: modelData[1]; font.pixelSize: 20; font.weight: Font.Bold }
                    Label { anchors.horizontalCenter: parent.horizontalCenter; text: modelData[0]; color: Theme.dim; font.pixelSize: 11 }
                }
            }
            NeonButton { anchors.verticalCenter: parent.verticalCenter; compact: true; icon: "stethoscope"; text: Tr.s.game_tab_lag; onClicked: App.gameTab = "lag" }
        }
    }
}
