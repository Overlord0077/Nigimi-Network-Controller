import QtQuick
import "../components"

// Все найденные звуки: поиск, избранное, клавиши. Внизу проигрыватель.
Item {
    id: tab
    readonly property int gap: 12

    SoundStart {
        id: start
        visible: Mic.state === "new"
        anchors { left: parent.left; right: parent.right; top: parent.top }
    }

    Item {
        id: tools
        anchors { left: parent.left; right: parent.right; top: start.visible ? start.bottom : parent.top; topMargin: start.visible ? tab.gap : 0 }
        height: 42
        Field { id: query; anchors { left: parent.left; verticalCenter: parent.verticalCenter } width: 230; icon: "search"; placeholderText: Tr.s.snd_search; onTextChanged: Sounds.search(text) }
        Segmented {
            anchors { left: query.right; leftMargin: 12; verticalCenter: parent.verticalCenter }
            value: Sounds.view
            options: [{ key: "all", text: Tr.s.snd_all }, { key: "stars", icon: "star", text: Tr.s.snd_stars }, { key: "short", text: Tr.s.snd_short }, { key: "music", text: Tr.s.snd_music }]
            onPicked: (key) => Sounds.setView(key)
        }
        Row {
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            spacing: 6
            TitleButton { anchors.verticalCenter: parent.verticalCenter; icon: "refresh-cw"; spin: Sounds.scanning; tip: Tr.s.snd_rescan; onClicked: Sounds.scan(true) }
            NeonButton { compact: true; icon: "file-plus-2"; text: Tr.s.snd_files; onClicked: Sounds.addFiles() }
            NeonButton { compact: true; icon: "folder-plus"; text: Tr.s.snd_folder; onClicked: Sounds.addFolder() }
        }
    }

    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: tools.bottom; topMargin: 4; bottom: player.top; bottomMargin: 10; leftMargin: -12; rightMargin: -14 }
        leftMargin: 12; rightMargin: 14; topMargin: 6; bottomMargin: 4
        clip: true
        spacing: 6
        model: Sounds.rows
        boundsBehavior: Flickable.StopAtBounds
        readonly property int column: width - 26
        delegate: SoundRow { width: list.column }
        footer: Item {
            width: list.column
            height: foot.text !== "" ? 34 : 0
            Label {
                id: foot
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideMiddle
                color: Theme.faint
                font.pixelSize: 12
                text: Sounds.shown === 0 ? "" : (Sounds.scanning ? Tr.f("snd_scanning", { place: Sounds.place }) : (Sounds.total > Sounds.shown ? Tr.f("snd_more", { n: Sounds.shown, all: Sounds.total }) : ""))
            }
        }
    }
    Empty {
        visible: list.count === 0
        anchors.centerIn: list
        icon: Sounds.scanning && Sounds.known === 0 ? "loader-circle" : (Sounds.view === "stars" ? "star" : "music")
        spin: Sounds.scanning && Sounds.known === 0
        title: Sounds.known > 0 ? "" : (Sounds.scanning ? Tr.s.snd_seek : Tr.s.snd_empty)
        text: Sounds.known > 0 ? (Sounds.view === "stars" && query.text === "" ? Tr.s.snd_stars_none : Tr.s.snd_none) : (Sounds.scanning ? Sounds.place : Tr.s.snd_empty_text)
    }

    SoundPlayer {
        id: player
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
    }
}
