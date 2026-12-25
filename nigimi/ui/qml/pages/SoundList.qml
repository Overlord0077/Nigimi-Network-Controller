import QtQuick
import "../components"

// Все найденные звуки: поиск, избранное, клавиши. Внизу проигрыватель.
Item {
    id: tab
    readonly property int gap: 12
    Component.onDestruction: Sounds.search("")
    Connections {
        target: Sounds
        function onArrived(at) {
            if (Sounds.query === "") query.text = ""
            list.positionViewAtIndex(at, ListView.Center)
        }
    }

    SoundStart {
        id: start
        visible: Mic.state === "new"
        anchors { left: parent.left; right: parent.right; top: parent.top }
    }

    Item {
        id: tools
        anchors { left: parent.left; right: parent.right; top: start.visible ? start.bottom : parent.top; topMargin: start.visible ? tab.gap : 0 }
        height: 84
        z: 2
        Item {
            id: upper
            anchors { left: parent.left; right: parent.right; top: parent.top }
            height: 42
            Field { id: query; anchors { left: parent.left; verticalCenter: parent.verticalCenter } width: 250; icon: "search"; placeholderText: Tr.s.snd_search; onTextChanged: Sounds.search(text) }
            Dropdown {
                id: order
                anchors { left: query.right; leftMargin: 10; verticalCenter: parent.verticalCenter }
                readonly property var ways: ["new", "name", "latin", "length", "size"]
                width: 210
                height: 38
                textRole: "text"
                model: ways.map((way) => ({ key: way, text: Tr.s["snd_sort_" + way] }))
                currentIndex: Math.max(0, ways.indexOf(Sounds.sort))
                onActivated: (i) => Sounds.setSort(ways[i])
            }
            TitleButton { anchors { left: order.right; leftMargin: 4; verticalCenter: parent.verticalCenter } icon: Sounds.back ? "arrow-up-narrow-wide" : "arrow-down-wide-narrow"; tip: Tr.s.snd_flip; onClicked: Sounds.flip() }
            Row {
                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                spacing: 6
                TitleButton { anchors.verticalCenter: parent.verticalCenter; icon: "refresh-cw"; spin: Sounds.scanning; tip: Tr.s.snd_rescan; onClicked: Sounds.scan(true) }
                NeonButton { compact: true; icon: "file-plus-2"; text: Tr.s.snd_files; onClicked: Sounds.addFiles() }
                NeonButton { compact: true; icon: "folder-plus"; text: Tr.s.snd_folder; onClicked: Sounds.addFolder() }
            }
        }
        Item {
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: 38
            Segmented {
                id: views
                anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                value: Sounds.view
                options: [{ key: "mine", text: Tr.s.snd_mine, tip: Tr.s.snd_mine_tip }, { key: "stars", icon: "star", text: Tr.s.snd_stars }, { key: "short", text: Tr.s.snd_short }, { key: "music", text: Tr.s.snd_music },
                          { key: "extra", text: Tr.s.snd_extra, tip: Tr.s.snd_extra_tip }, { key: "all", text: Tr.s.snd_all }]
                onPicked: (key) => Sounds.setView(key)
            }
            Row {
                anchors { left: views.right; leftMargin: 12; right: which.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
                visible: Sounds.folder !== ""
                spacing: 4
                Icon { anchors.verticalCenter: parent.verticalCenter; name: "folder-open"; size: 15; color: Theme.accent }
                Label { anchors.verticalCenter: parent.verticalCenter; width: Math.min(implicitWidth, parent.width - 60); text: Sounds.folder; font.pixelSize: 13 }
                TitleButton { icon: "x"; tip: Tr.s.snd_place_all; onClicked: Sounds.openFolder("") }
            }
            NeonButton { id: which; anchors { right: parent.right; verticalCenter: parent.verticalCenter } enabled: Sounds.known > 0; compact: true; icon: "folders"; text: Tr.s.snd_places; onClicked: places.visible ? places.close() : places.open() }
            SoundPlaces { id: places; x: parent.width - width; y: parent.height + 4 }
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
        text: Sounds.known > 0 ? (query.text !== "" ? Tr.s.snd_none : (Sounds.view === "stars" ? Tr.s.snd_stars_none : (Sounds.view === "extra" ? Tr.s.snd_extra_none : Tr.s.snd_none))) : (Sounds.scanning ? Sounds.place : Tr.s.snd_empty_text)
    }

    SoundPlayer {
        id: player
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
    }
}
