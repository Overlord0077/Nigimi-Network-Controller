import QtQuick
import "../components"

// Какие игры включают режим и что делать с фоновыми программами, пока он работает.
Item {
    id: page
    readonly property int gap: Theme.gap
    Component.onCompleted: Game.refreshBackground()
    Connections { target: Game; function onChanged() { if (!Game.busy) again.restart() } }
    Timer { id: again; interval: 700; onTriggered: Game.refreshBackground() }

    // --- игры --------------------------------------------------------------------------------
    Card {
        id: library
        anchors.left: parent.left
        width: Math.round((page.width - page.gap) * 0.45)
        height: page.height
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
                AppIcon { id: pic; size: 24; path: row.path; letter: row.name; anchors { left: parent.left; verticalCenter: parent.verticalCenter } }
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
