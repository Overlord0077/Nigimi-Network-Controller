import QtQuick
import "../components"

// Игровой режим: три вкладки под одним заголовком.
Item {
    PageHead {
        id: head
        title: Tr.s.nav_game
        text: Tr.s["game_text_" + App.gameTab]
        tabs: [{ key: "mode", icon: "swords", text: Tr.s.game_tab_mode }, { key: "lag", icon: "stethoscope", text: Tr.s.game_tab_lag },
               { key: "lists", icon: "list-checks", text: Tr.s.game_tab_lists }]
        tab: App.gameTab
        onPicked: (key) => App.gameTab = key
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
    Loader {
        anchors { left: parent.left; right: parent.right; top: head.bottom; topMargin: 8; bottom: parent.bottom }
        source: ({ "mode": "GameMode.qml", "lag": "GameLag.qml", "lists": "GameLists.qml" })[App.gameTab]
    }
}
