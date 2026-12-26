import QtQuick
import QtQuick.Controls.Basic as C
import "../components"

// Мои видео: посмотреть, показать в папке, скопировать для Discord или убрать.
Item {
    id: tab
    Component.onCompleted: Video.refresh()

    Item {
        id: tools
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 38
        Icon { id: pic; anchors { left: parent.left; verticalCenter: parent.verticalCenter } name: "folder"; size: 17; color: Theme.dim }
        Label { anchors { left: pic.right; leftMargin: 9; right: open.left; rightMargin: 12; verticalCenter: parent.verticalCenter } text: Video.folder; elide: Text.ElideMiddle; color: Theme.dim; font.pixelSize: 13 }
        NeonButton { id: open; anchors { right: parent.right; verticalCenter: parent.verticalCenter } compact: true; icon: "folder-open"; text: Tr.s.vid_folder_open; onClicked: Video.openFolder() }
    }
    GridView {
        id: grid
        readonly property int columns: Math.max(3, Math.floor(width / 330))
        anchors { left: parent.left; right: parent.right; top: tools.bottom; bottom: parent.bottom; topMargin: 6; leftMargin: -8; rightMargin: -14 }
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        cellWidth: Math.floor((width - 14) / columns)
        cellHeight: Math.round((cellWidth - 32) * 9 / 16) + 76
        model: Video.list
        C.ScrollBar.vertical: ThinBar { policy: grid.contentHeight > grid.height + 1 ? C.ScrollBar.AlwaysOn : C.ScrollBar.AlwaysOff }
        delegate: Item {
            id: cell
            required property string key
            required property string name
            required property string when
            required property real length
            required property real bytes
            required property string shot
            width: grid.cellWidth
            height: grid.cellHeight
            VideoCard {
                anchors { fill: parent; margins: 8 }
                fill: true
                name: cell.name
                note: cell.when + " · " + Fmt.size(cell.bytes)
                shot: cell.shot
                icon: "film"
                badge: cell.length > 0 ? Fmt.clock(cell.length) : Tr.s.vid_cut_off
                onClicked: Video.play(cell.key)
                TitleButton { width: 30; height: 30; icon: "copy"; tip: Tr.s.vid_copy; onClicked: Video.copy(cell.key) }
                TitleButton { width: 30; height: 30; icon: "folder-open"; tip: Tr.s.vid_show; onClicked: Video.reveal(cell.key) }
                TitleButton { width: 30; height: 30; icon: "trash-2"; danger: true; tip: Tr.s.vid_remove; onClicked: win.confirm({ title: Tr.s.vid_remove_ask, text: cell.name + " · " + cell.when, accept: Tr.s.vid_remove, danger: true, onAccept: () => Video.remove(cell.key) }) }
            }
        }
    }
    Empty { visible: grid.count === 0; anchors.centerIn: parent; icon: "film"; title: Tr.s.vid_empty; text: Tr.f("vid_empty_text", { key: Settings.hotkeyFilm || "–" }) }
}
