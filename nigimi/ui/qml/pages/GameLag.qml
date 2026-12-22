import QtQuick
import "../components"

// Почему лагает: подвисания этой игры с причинами и итоги прошлых игр.
Item {
    id: page
    readonly property int gap: Theme.gap
    function when(ms, form) { return Qt.formatDateTime(new Date(ms), form) }
    function span(seconds) {
        var m = Math.round(seconds / 60)
        return m < 60 ? Tr.f("span_min", { m: Math.max(1, m) }) : Tr.f("span_hour", { h: Math.floor(m / 60), m: m % 60 })
    }

    Card {
        id: ask
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 84
        active: Lag.playing
        IconBox { id: badge; anchors { left: parent.left; verticalCenter: parent.verticalCenter } icon: "stethoscope"; size: 44; lit: Lag.playing }
        Column {
            anchors { left: badge.right; leftMargin: 16; right: go.left; rightMargin: 18; verticalCenter: parent.verticalCenter }
            spacing: 3
            Label { width: parent.width; strong: true; font.pixelSize: 15; text: !Settings.box ? Tr.s.lag_off : (Lag.playing ? Tr.f("lag_now", { name: Game.gameName }) : Tr.s.lag_wait) }
            Label { width: parent.width; color: Theme.dim; font.pixelSize: 13; wrapMode: Text.WordWrap; maximumLineCount: 2; lineHeight: 1.15; text: Tr.f("lag_how", { key: Settings.hotkeyLag || "–" }) }
        }
        NeonButton {
            id: go
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            kind: "solid"
            icon: !Settings.box ? "power" : "scan-search"
            busy: Lag.busy
            enabled: !Settings.box || (Lag.playing && !Lag.busy)
            text: !Settings.box ? Tr.s.lag_turn_on : Tr.s.lag_ask
            onClicked: Settings.box ? Lag.ask() : Settings.set("box", true)
        }
    }

    Card {
        id: found
        anchors { left: parent.left; top: ask.bottom; topMargin: page.gap; bottom: parent.bottom }
        width: Math.round((page.width - page.gap) * 0.60)
        padding: 18
        Label { id: foundHead; text: Tr.s.lag_events; strong: true; font.pixelSize: 15 }
        ListView {
            id: events
            anchors { left: parent.left; right: parent.right; rightMargin: -8; top: foundHead.bottom; topMargin: 10; bottom: parent.bottom; bottomMargin: -6 }
            clip: true
            spacing: 4
            model: Lag.events
            boundsBehavior: Flickable.StopAtBounds
            delegate: Item {
                id: row
                required property real at
                required property bool asked
                required property string icon_
                required property string tone
                required property string title
                required property string text
                required property string more
                required property string blame
                required property real fps
                required property real worst
                required property int index
                width: ListView.view.width - 8
                height: body.implicitHeight + 22
                IconBox { id: pic; anchors { left: parent.left; top: parent.top; topMargin: 10 } icon: row.icon_; tone: row.tone; size: 34 }
                Column {
                    id: body
                    anchors { left: pic.right; leftMargin: 14; right: parent.right; top: parent.top; topMargin: 10 }
                    spacing: 3
                    Item {
                        width: parent.width
                        height: name.implicitHeight
                        Label { id: name; anchors { left: parent.left; right: time.left; rightMargin: 12 } text: row.title; font.weight: Font.DemiBold; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                        Label { id: time; anchors.right: parent.right; text: page.when(row.at, "HH:mm:ss"); color: Theme.faint; font.pixelSize: 12 }
                    }
                    Label { width: parent.width; text: row.text; color: Theme.dim; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.15 }
                    Label { width: parent.width; visible: row.blame !== ""; text: row.blame; color: Theme.warn; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.15 }
                    Label { width: parent.width; visible: row.more !== ""; text: Tr.s.lag_also + " " + row.more.split("\n").join("; "); color: Theme.faint; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.15 }
                    Label { visible: !row.asked && row.worst > 0; text: Tr.f("lag_froze", { ms: Math.round(row.worst) }); color: Theme.faint; font.pixelSize: 12 }
                }
                Rectangle { visible: row.index < events.count - 1; anchors { left: body.left; right: parent.right; bottom: parent.bottom } height: 1; color: Theme.alpha(Theme.line, 0.7) }
            }
        }
        Empty { visible: events.count === 0; anchors { centerIn: parent; verticalCenterOffset: 10 } icon: Lag.playing ? "circle-check" : "gamepad-2"; text: Lag.playing ? Tr.s.lag_events_none : Tr.s.lag_events_wait }
    }

    Card {
        anchors { right: parent.right; top: found.top; bottom: parent.bottom }
        width: page.width - found.width - page.gap
        padding: 18
        Item {
            id: pastHead
            width: parent.width
            height: 20
            Label { anchors { left: parent.left; verticalCenter: parent.verticalCenter } text: Tr.s.lag_past; strong: true; font.pixelSize: 15 }
            NeonButton { visible: past.count > 0; anchors { right: parent.right; rightMargin: -8; verticalCenter: parent.verticalCenter } kind: "quiet"; compact: true; icon: "trash-2"; text: Tr.s.lag_clear; onClicked: Lag.clearHistory() }
        }
        ListView {
            id: past
            anchors { left: parent.left; right: parent.right; rightMargin: -8; top: pastHead.bottom; topMargin: 10; bottom: parent.bottom; bottomMargin: -6 }
            clip: true
            spacing: 4
            model: Lag.sessions
            boundsBehavior: Flickable.StopAtBounds
            delegate: Item {
                id: game
                required property string name
                required property real at
                required property int seconds
                required property real fps
                required property real low
                required property int freezes
                required property string why
                width: ListView.view.width - 8
                height: words.implicitHeight + 18
                Column {
                    id: words
                    anchors { left: parent.left; right: rate.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
                    spacing: 2
                    Label { width: parent.width; text: game.name; font.weight: Font.DemiBold }
                    Label { width: parent.width; text: page.when(game.at, "dd.MM HH:mm") + ", " + page.span(game.seconds); color: Theme.dim; font.pixelSize: 12 }
                    Label { width: parent.width; text: game.freezes > 0 ? Tr.f("lag_count", { n: game.freezes }) + (game.why !== "" ? ": " + game.why : "") : Tr.s.lag_smooth; color: game.freezes > 0 ? Theme.warn : Theme.ok; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                }
                Column {
                    id: rate
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    Heading { anchors.right: parent.right; text: game.fps > 0 ? Math.round(game.fps) + " FPS" : "–"; font.pixelSize: 16 }
                    Label { anchors.right: parent.right; text: "1%: " + (game.low > 0 ? Math.round(game.low) : "–"); color: Theme.dim; font.pixelSize: 12 }
                }
            }
        }
        Empty { visible: past.count === 0; anchors { centerIn: parent; verticalCenterOffset: 10 } icon: "chart-no-axes-combined"; text: Tr.s.lag_past_none }
    }
}
