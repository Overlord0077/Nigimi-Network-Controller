import QtQuick
import "../components"

// Карта диска: заходишь в папки и сразу видишь, что занимает место.
Item {
    id: page
    readonly property int gap: Theme.gap
    Component.onCompleted: Files.refresh()

    // --- диски ------------------------------------------------------------------------------
    Row {
        id: disks
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 84
        spacing: page.gap
        Repeater {
            model: Files.drives
            Card {
                id: disk
                required property string letter
                required property string label
                required property real total
                required property real free
                readonly property real used: 1 - free / Math.max(1, total)
                readonly property color tint: used > 0.95 ? Theme.mute : (used > 0.87 ? Theme.warn : Theme.accent)
                readonly property bool chosen: Files.drive === letter
                width: Math.min(300, (disks.width - disks.spacing * (Files.drives.count - 1)) / Math.max(1, Files.drives.count))
                height: disks.height
                padding: 14
                hoverable: true
                active: chosen && (Files.ready || Files.busy)
                activeFocusOnTab: true
                Accessible.role: Accessible.Button
                Accessible.name: letter
                Keys.onReturnPressed: Files.scan(letter)
                Keys.onSpacePressed: Files.scan(letter)
                IconBox { id: pic; anchors { left: parent.left; verticalCenter: parent.verticalCenter } icon: "hard-drive"; size: 40; tone: disk.tint }
                Column {
                    anchors { left: pic.right; leftMargin: 14; right: parent.right; verticalCenter: parent.verticalCenter }
                    spacing: 6
                    Label { width: parent.width; text: disk.letter + ":" + (disk.label !== "" ? "  " + disk.label : ""); font.weight: Font.DemiBold }
                    Meter { width: parent.width; value: disk.used; tone: disk.tint }
                    Label { width: parent.width; text: Tr.f("files_free", { free: Fmt.size(disk.free), total: Fmt.size(disk.total) }); color: Theme.dim; font.pixelSize: 12 }
                }
                MouseArea { anchors.fill: parent; anchors.margins: -14; enabled: !Files.busy; cursorShape: Qt.PointingHandCursor; onClicked: Files.scan(disk.letter) }
            }
        }
    }

    // --- содержимое ----------------------------------------------------------------------------
    Card {
        id: box
        anchors { left: parent.left; right: parent.right; top: disks.bottom; topMargin: page.gap; bottom: parent.bottom }
        padding: 16
        Item {
            id: bar
            visible: Files.ready
            width: parent.width
            height: 34
            NeonButton { id: back; anchors { left: parent.left; verticalCenter: parent.verticalCenter } visible: Files.view === "folders"; compact: true; kind: "quiet"; icon: "corner-left-up"; text: Tr.s.files_up; enabled: Files.path.length > 3; onClicked: Files.up() }
            Label { anchors { left: back.visible ? back.right : parent.left; leftMargin: 10; right: ways.left; rightMargin: 14; verticalCenter: parent.verticalCenter } text: Files.view === "folders" ? Files.path : Tr.f("files_big", { disk: Files.drive }); strong: true; elide: Text.ElideMiddle }
            Segmented {
                id: ways
                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                value: Files.view
                options: [{ key: "folders", icon: "folder", text: Tr.s.files_folders }, { key: "big", icon: "files", text: Tr.s.files_biggest }]
                onPicked: (key) => Files.setView(key)
            }
        }
        ListView {
            id: list
            visible: Files.ready
            anchors { left: parent.left; right: parent.right; rightMargin: -6; top: bar.bottom; topMargin: 8; bottom: parent.bottom; bottomMargin: -6 }
            clip: true
            model: Files.rows
            spacing: 2
            boundsBehavior: Flickable.StopAtBounds
            delegate: Item {
                id: row
                required property string path
                required property string name
                required property real size
                required property real share
                required property string kind
                required property string where
                required property string locked
                required property bool busy
                readonly property bool folder: kind === "folder"
                width: ListView.view.width - 6
                height: where !== "" ? 48 : 40
                Rectangle { anchors.fill: parent; radius: 9; color: Theme.alpha(Theme.accent, over.hovered && row.kind !== "rest" ? 0.07 : 0) }
                HoverHandler { id: over }
                MouseArea { anchors.fill: parent; enabled: row.folder; cursorShape: row.folder ? Qt.PointingHandCursor : Qt.ArrowCursor; onClicked: Files.enter(row.path) }
                Icon { id: pic; anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter } name: row.folder ? "folder" : (row.kind === "rest" ? "layers" : "file"); size: 19; color: row.folder ? Theme.accent : Theme.dim }
                Column {
                    anchors { left: pic.right; leftMargin: 12; right: meter.left; rightMargin: 14; verticalCenter: parent.verticalCenter }
                    Label { width: parent.width; text: row.name; font.weight: Font.Medium; font.pixelSize: 13; color: row.kind === "rest" ? Theme.dim : Theme.text; elide: Text.ElideMiddle }
                    Label { width: parent.width; visible: row.where !== ""; text: row.where; color: Theme.faint; font.pixelSize: 11; elide: Text.ElideMiddle }
                }
                Meter { id: meter; anchors { right: amount.left; rightMargin: 14; verticalCenter: parent.verticalCenter } width: 150; value: row.share; tone: row.kind === "rest" ? Theme.faint : Theme.accent }
                Heading { id: amount; anchors { right: acts.left; rightMargin: 12; verticalCenter: parent.verticalCenter } width: 82; horizontalAlignment: Text.AlignRight; text: Fmt.size(row.size); font.pixelSize: 14 }
                Row {
                    id: acts
                    anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter }
                    width: 66
                    spacing: 4
                    layoutDirection: Qt.RightToLeft
                    TitleButton { visible: row.kind !== "rest" && row.locked === ""; width: 30; height: 30; icon: "trash-2"; danger: true; tip: Tr.s.files_delete
                        onClicked: win.confirm({ title: Tr.f("files_ask", { name: row.name }), text: Tr.f("files_ask_text", { size: Fmt.size(row.size) }), accept: Tr.s.files_delete, danger: true, onAccept: function () { Files.remove(row.path) } }) }
                    Item {
                        visible: row.kind !== "rest" && row.locked !== ""
                        width: 30; height: 30
                        Icon { anchors.centerIn: parent; name: "lock"; size: 14; color: Theme.faint }
                        HoverHandler { id: why }
                        Tip { text: Tr.s["files_locked_" + row.locked] || ""; shown: why.hovered }
                    }
                    TitleButton { visible: row.kind !== "rest"; width: 30; height: 30; icon: "folder-open"; tip: Tr.s.files_show; onClicked: Files.reveal(row.path) }
                }
            }
        }
        Column {
            visible: !Files.ready
            anchors.centerIn: parent
            width: 440
            spacing: 14
            Icon { anchors.horizontalCenter: parent.horizontalCenter; name: "folder-search"; size: 44; weight: 1.6; color: Files.busy ? Theme.accent : Theme.faint }
            Heading { width: parent.width; horizontalAlignment: Text.AlignHCenter; font.pixelSize: 18; text: Files.busy ? Tr.f("files_scanning", { disk: Files.drive, n: Math.round(Files.progress * 100) }) : Tr.s.files_pick }
            Label { visible: !Files.busy; width: parent.width; horizontalAlignment: Text.AlignHCenter; text: Tr.s.files_pick_text; color: Theme.dim; font.pixelSize: 13; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.2 }
            Meter { visible: Files.busy; width: parent.width; value: Files.progress }
            NeonButton { visible: Files.busy; anchors.horizontalCenter: parent.horizontalCenter; compact: true; kind: "quiet"; icon: "x"; text: Tr.s.cancel; onClicked: Files.cancel() }
        }
    }
}
