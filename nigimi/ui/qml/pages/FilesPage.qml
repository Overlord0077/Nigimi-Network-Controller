import QtQuick
import "../components"

// Файлы: очистка, карта диска и размеры игр.
Item {
    PageHead {
        id: head
        title: Tr.s.nav_files
        text: Tr.s["files_text_" + App.filesTab]
        tabs: [{ key: "clean", icon: "brush-cleaning", text: Tr.s.files_tab_clean }, { key: "disk", icon: "hard-drive", text: Tr.s.files_tab_disk },
               { key: "games", icon: "gamepad-2", text: Tr.s.files_tab_games }]
        tab: App.filesTab
        onPicked: (key) => App.filesTab = key
    }
    Loader {
        anchors { left: parent.left; right: parent.right; top: head.bottom; topMargin: 8; bottom: parent.bottom }
        source: ({ "clean": "FilesClean.qml", "disk": "FilesDisk.qml", "games": "FilesGames.qml" })[App.filesTab]
    }
}
