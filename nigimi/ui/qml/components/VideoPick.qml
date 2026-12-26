import QtQuick
import QtQuick.Controls.Basic as C

// Окошко «Что снимать», как в Discord: программы и экраны с живыми картинками.
C.Popup {
    id: root
    property string tab: "apps"
    parent: C.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(parent ? parent.width - 80 : 860, 860)
    height: Math.min(parent ? parent.height - 80 : 580, 580)
    modal: true
    focus: true
    padding: 0
    onAboutToShow: { tab = Video.goal.kind === "screen" && !Video.auto ? "screens" : "apps"; Video.pick(true) }
    onClosed: Video.pick(false)
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 140 } NumberAnimation { property: "scale"; from: 0.97; to: 1; duration: 180; easing.type: Easing.OutCubic } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 120 } }
    C.Overlay.modal: Rectangle { color: Theme.veil }
    background: NeonRect { radius: 20; stroke: 1.4; spread: 20; glow: 0.4; fillA: Theme.panel; fillB: Theme.alpha(Theme.far, 0.98) }

    contentItem: Item {
        LayoutMirroring.enabled: Tr.rtl
        LayoutMirroring.childrenInherit: true
        Column {
            id: top
            anchors { left: parent.left; right: shut.left; top: parent.top; leftMargin: 26; topMargin: 22 }
            spacing: 4
            Heading { text: Tr.s.vid_change; font.pixelSize: 19 }
            Label { width: parent.width; text: Tr.s.vid_pick_text; color: Theme.dim; font.pixelSize: 13 }
        }
        TitleButton { id: shut; anchors { right: parent.right; top: parent.top; rightMargin: 18; topMargin: 18 } icon: "x"; tip: Tr.s.cancel; onClicked: root.close() }
        Segmented {
            id: tabs
            anchors { left: parent.left; top: top.bottom; leftMargin: 26; topMargin: 14 }
            value: root.tab
            options: [{ key: "apps", icon: "app-window", text: Tr.s.vid_pick_apps }, { key: "screens", icon: "monitor", text: Tr.s.vid_pick_screens }]
            onPicked: (key) => root.tab = key
        }
        GridView {
            id: grid
            readonly property int columns: 3
            anchors { left: parent.left; right: parent.right; top: tabs.bottom; bottom: parent.bottom; leftMargin: 20; rightMargin: 14; topMargin: 10; bottomMargin: 14 }
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            cellWidth: Math.floor((width - 10) / columns)
            cellHeight: Math.round((cellWidth - 28) * 9 / 16) + 72
            model: root.tab === "screens" ? Video.screens : Video.apps
            C.ScrollBar.vertical: ThinBar { policy: grid.contentHeight > grid.height + 1 ? C.ScrollBar.AlwaysOn : C.ScrollBar.AlwaysOff }
            delegate: Item {
                id: cell
                required property string key
                required property string name
                required property string note
                required property string path
                required property string shot
                required property bool asleep
                required property bool chosen
                width: grid.cellWidth
                height: grid.cellHeight
                VideoCard {
                    anchors { fill: parent; margins: 6 }
                    name: cell.name
                    note: cell.asleep ? Tr.s.vid_asleep : cell.note
                    path: cell.path
                    shot: cell.shot
                    icon: cell.key === "auto" ? "gamepad-2" : (root.tab === "screens" ? "monitor" : "")
                    chosen: cell.chosen
                    onClicked: { Video.choose(cell.key); root.close() }
                }
            }
        }
    }
}
