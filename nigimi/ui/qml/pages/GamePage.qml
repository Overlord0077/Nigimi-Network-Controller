import QtQuick
import "../components"

// Игровой режим: что он делает, честный замер, список игр и фоновые программы.
Item {
    id: page
    readonly property int gap: Theme.gap
    readonly property real topH: 336
    readonly property real leftW: Math.round((width - gap) * 0.53)
    Component.onCompleted: Game.refreshBackground()
    Connections { target: Game; function onChanged() { if (!Game.busy) again.restart() } }
    Timer { id: again; interval: 700; onTriggered: Game.refreshBackground() }

    PageHead {
        id: head
        title: Tr.s.nav_game
        text: Tr.s.game_text
        Row {
            anchors.verticalCenter: parent.verticalCenter
            spacing: 12
            Label { anchors.verticalCenter: parent.verticalCenter; text: Tr.s.game_auto; color: Theme.dim; font.pixelSize: 13 }
            NeonSwitch { anchors.verticalCenter: parent.verticalCenter; checked: Settings.gameAuto; label: Tr.s.game_auto; onToggled: (v) => Settings.set("game_auto", v) }
        }
        Item { width: 6; height: 1 }
        NeonButton {
            kind: "solid"
            tone: Game.active ? Theme.ok : Theme.accent
            icon: Game.active ? "power" : "swords"
            busy: Game.busy
            enabled: !Game.busy && Game.benchState !== "running"
            text: Game.active ? Tr.s.game_stop : Tr.s.game_start
            onClicked: Game.toggle()
        }
    }

    // --- шаги ---------------------------------------------------------------------------
    Card {
        id: steps
        anchors.left: parent.left
        y: head.height + page.gap
        width: page.leftW
        height: page.topH
        active: Game.active
        tone: Theme.ok
        tone2: Theme.accent
        padding: 20

        Item {
            id: stepsHead
            width: parent.width
            height: 28
            Label { anchors { left: parent.left; verticalCenter: parent.verticalCenter } text: Tr.s.game_does; strong: true; font.pixelSize: 16 }
            Chip {
                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                icon: Game.gameName !== "" ? "gamepad-2" : "moon-star"
                tone: Game.gameName !== "" ? Theme.ok : Theme.dim
                text: Game.gameName !== "" ? Game.gameName : Tr.s.game_none
            }
        }
        Column {
            anchors { left: parent.left; right: parent.right; top: stepsHead.bottom; topMargin: 8 }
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
                    height: 52
                    icon: icon_
                    divider: index < 4
                    lit: on
                    tone: !Game.active ? Theme.accent : (state_ === "fail" ? Theme.mute : (state_ === "ok" ? Theme.ok : Theme.accent))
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
        y: steps.y
        width: page.width - page.leftW - page.gap
        height: page.topH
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

    // --- игры --------------------------------------------------------------------------------
    Card {
        id: library
        anchors.left: parent.left
        y: steps.y + page.topH + page.gap
        width: Math.round((page.width - page.gap) * 0.42)
        height: page.height - y
        padding: 18
        Item {
            id: gamesHead
            width: parent.width
            height: 28
            Label { anchors { left: parent.left; verticalCenter: parent.verticalCenter } text: Tr.f("games_title", { n: Game.gameCount }); strong: true; font.pixelSize: 15 }
            NeonButton { anchors { right: parent.right; rightMargin: -8; verticalCenter: parent.verticalCenter } kind: "quiet"; compact: true; icon: "plus"; text: Tr.s.dash_add; onClicked: App.pickProgram("game") }
        }
        ListView {
            anchors { left: parent.left; right: parent.right; rightMargin: -8; top: gamesHead.bottom; topMargin: 8; bottom: parent.bottom; bottomMargin: -6 }
            clip: true
            model: Game.games
            spacing: 2
            boundsBehavior: Flickable.StopAtBounds
            delegate: Item {
                id: row
                required property string key
                required property string name
                required property string path
                required property string source
                required property bool running
                width: ListView.view.width - 8
                height: 38
                HoverHandler { id: over }
                AppIcon { id: pic; size: 24; path: row.path; anchors { left: parent.left; verticalCenter: parent.verticalCenter } }
                Label { anchors { left: pic.right; leftMargin: 12; right: tail.left; rightMargin: 8; verticalCenter: parent.verticalCenter } text: row.name; font.pixelSize: 13; font.weight: Font.Medium }
                Row {
                    id: tail
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    spacing: 6
                    Chip { anchors.verticalCenter: parent.verticalCenter; visible: row.running; tone: Theme.ok; icon: "play"; text: Tr.s.game_running }
                    Label { anchors.verticalCenter: parent.verticalCenter; visible: !row.running && !over.hovered; text: Tr.s["src_" + row.source] || ""; font.pixelSize: 12; color: Theme.faint }
                    TitleButton { visible: over.hovered; width: 28; height: 28; icon: "x"; tip: Tr.s.game_remove; onClicked: Game.removeGame(row.key) }
                }
            }
        }
        Empty { visible: Game.gameCount === 0; anchors { centerIn: parent; verticalCenterOffset: 14 } icon: "gamepad-2"; text: Tr.s.games_empty }
    }

    // --- фоновые программы ----------------------------------------------------------------------
    Card {
        anchors.right: parent.right
        y: library.y
        width: page.width - library.width - page.gap
        height: library.height
        padding: 18
        Item {
            id: backHead
            width: parent.width
            height: 28
            Label { anchors { left: parent.left; verticalCenter: parent.verticalCenter } text: Tr.s.back_title; strong: true; font.pixelSize: 15 }
            NeonButton { anchors { right: parent.right; rightMargin: -8; verticalCenter: parent.verticalCenter } kind: "quiet"; compact: true; icon: "plus"; text: Tr.s.dash_add; onClicked: App.pickProgram("background") }
        }
        ListView {
            id: backs
            anchors { left: parent.left; right: parent.right; rightMargin: -8; top: backHead.bottom; topMargin: 8; bottom: parent.bottom; bottomMargin: -6 }
            clip: true
            model: Game.background
            spacing: 2
            boundsBehavior: Flickable.StopAtBounds
            delegate: Item {
                id: prog
                required property string exe
                required property string name
                required property string path
                required property bool eco
                required property int net
                required property int count
                width: ListView.view.width - 8
                height: 42
                AppIcon { id: pic2; size: 24; path: prog.path; anchors { left: parent.left; verticalCenter: parent.verticalCenter } }
                Label { anchors { left: pic2.right; leftMargin: 12; right: ctl.left; rightMargin: 8; verticalCenter: parent.verticalCenter } text: prog.name; font.pixelSize: 13; font.weight: Font.Medium }
                Row {
                    id: ctl
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    spacing: 14
                    Segmented {
                        anchors.verticalCenter: parent.verticalCenter
                        cell: 34
                        value: prog.net
                        options: [
                            { key: 0, icon: "wifi", tip: Tr.s.back_free },
                            { key: 1, icon: "gauge", tip: Tr.s.back_limit, tone: Theme.limit },
                            { key: 2, icon: "wifi-off", tip: Tr.s.back_mute, tone: Theme.mute }
                        ]
                        onPicked: (key) => Game.setBackground(prog.exe, "net", key)
                    }
                    Segmented {
                        anchors.verticalCenter: parent.verticalCenter
                        cell: 34
                        value: prog.eco
                        options: [
                            { key: false, icon: "zap", tip: Tr.s.back_full },
                            { key: true, icon: "leaf", tip: Tr.s.back_eco, tone: Theme.ok }
                        ]
                        onPicked: (key) => Game.setBackground(prog.exe, "eco", key)
                    }
                }
            }
        }
        Empty { visible: backs.count === 0; anchors { centerIn: parent; verticalCenterOffset: 14 } icon: "leaf"; text: Tr.s.back_empty }
    }
}
