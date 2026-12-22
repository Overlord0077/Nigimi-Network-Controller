import QtQuick
import "../components"

// Сколько занимают игры: размер берётся у магазина, папки игр не открываются.
Item {
    Component.onCompleted: Files.refresh()
    ListView {
        id: list
        anchors { fill: parent; leftMargin: -12; rightMargin: -14 }
        leftMargin: 12; rightMargin: 14; topMargin: 6; bottomMargin: 10
        clip: true
        spacing: 8
        model: Files.games
        boundsBehavior: Flickable.StopAtBounds
        readonly property real most: count > 0 ? Math.max(1, model.get(0).size) : 1
        header: Item {
            width: ListView.view ? ListView.view.width - 26 : 0
            height: Files.gamesSize > 0 ? 40 : 0
            visible: Files.gamesSize > 0
            Label { anchors { left: parent.left; verticalCenter: parent.verticalCenter; verticalCenterOffset: -4 } text: Tr.f("files_games_total", { size: Fmt.size(Files.gamesSize) }); strong: true; font.pixelSize: 15 }
        }
        delegate: Card {
            id: row
            required property string name
            required property string path
            required property string source
            required property real size
            required property string disk
            required property string number
            required property string folder
            width: ListView.view.width - 26
            height: 56
            padding: 0
            radius: 14
            hoverable: true
            AppIcon { id: pic; size: 30; path: row.path; letter: row.name; anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter } }
            Column {
                anchors { left: pic.right; leftMargin: 14; verticalCenter: parent.verticalCenter }
                width: 280
                Label { width: parent.width; text: row.name; font.weight: Font.Medium }
                Label { width: parent.width; text: (Tr.s["src_" + row.source] || "") + (row.disk !== "" ? ", " + Tr.f("files_on_disk", { disk: row.disk }) : ""); color: Theme.faint; font.pixelSize: 12 }
            }
            Meter { visible: row.size > 0; anchors { left: pic.right; leftMargin: 308; right: amount.left; rightMargin: 16; verticalCenter: parent.verticalCenter } value: row.size / list.most }
            Heading { id: amount; anchors { right: acts.left; rightMargin: 14; verticalCenter: parent.verticalCenter } width: 88; horizontalAlignment: Text.AlignRight; text: row.size > 0 ? Fmt.size(row.size) : "–"; font.pixelSize: 15; color: row.size > 0 ? Theme.text : Theme.faint }
            Row {
                id: acts
                anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                width: 156
                spacing: 6
                layoutDirection: Qt.RightToLeft
                NeonButton { visible: row.number !== ""; compact: true; kind: "quiet"; icon: "trash-2"; text: Tr.s.files_uninstall; onClicked: Files.uninstall(row.number) }
                TitleButton { visible: row.folder !== ""; anchors.verticalCenter: parent.verticalCenter; width: 32; height: 32; icon: "folder-open"; tip: Tr.s.files_show; onClicked: Files.reveal(row.folder) }
            }
        }
    }
    Empty { visible: list.count === 0; anchors.centerIn: parent; icon: "gamepad-2"; text: Tr.s.files_games_none }
}
