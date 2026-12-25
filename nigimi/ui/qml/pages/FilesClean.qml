import QtQuick
import "../components"

// Очистка: сколько лишнего нашлось и что из этого убрать.
Item {
    id: page
    readonly property int gap: Theme.gap
    // мусор самой Windows, программ и видеокарты: у каждого свой цвет
    readonly property var kinds: ({ "browsers": Theme.accent2, "chats": Theme.accent2, "launchers": Theme.accent2, "drivers": Theme.spark, "shaders": Theme.spark, "recycle": Theme.spark2 })
    Component.onCompleted: { Files.refresh(); if (!Cleanup.scanned) Cleanup.scan() }

    // --- очистка ------------------------------------------------------------------------------
    Card {
        id: clean
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
        width: Math.round((page.width - page.gap) * 0.36)
        padding: 22
        Label { id: cleanHead; anchors.left: parent.left; text: Tr.s.clean_title; strong: true; font.pixelSize: 16 }
        NeonButton {
            anchors { right: parent.right; rightMargin: -8; verticalCenter: cleanHead.verticalCenter }
            kind: "quiet"; compact: true; icon: "refresh-cw"
            text: Tr.s.clean_scan
            busy: Cleanup.busy === "scan"
            enabled: Cleanup.busy === ""
            onClicked: Cleanup.scan()
        }
        Row {
            id: sum
            anchors { left: parent.left; top: cleanHead.bottom; topMargin: 14 }
            spacing: 8
            Heading { id: big; text: Fmt.pair(Cleanup.total)[0]; font.pixelSize: 44; font.weight: Font.Bold; color: Cleanup.total > 0 ? Theme.accent : Theme.dim }
            Heading { anchors.baseline: big.baseline; text: Fmt.pair(Cleanup.total)[1]; font.pixelSize: 19; color: Theme.dim }
        }
        Label { id: sumText; anchors { left: parent.left; top: sum.bottom; topMargin: 2 } text: Cleanup.busy === "scan" ? Tr.s.clean_scanning : Tr.s.clean_can; color: Theme.dim; font.pixelSize: 13 }
        // сколько места на дисках сейчас
        Column {
            anchors { left: parent.left; right: parent.right; top: sumText.bottom; topMargin: 26 }
            spacing: 14
            Repeater {
                model: Files.drives
                Column {
                    id: disk
                    required property string letter
                    required property real total
                    required property real free
                    required property int index
                    readonly property real used: 1 - free / Math.max(1, total)
                    visible: index < 4
                    width: parent.width
                    spacing: 6
                    Label { width: parent.width; text: disk.letter + ":  " + Tr.f("files_free", { free: Fmt.size(disk.free), total: Fmt.size(disk.total) }); color: Theme.dim; font.pixelSize: 12 }
                    Meter { width: parent.width; value: disk.used; tone: disk.used > 0.95 ? Theme.mute : (disk.used > 0.87 ? Theme.warn : Theme.accent) }
                }
            }
        }
        Column {
            id: foot
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            spacing: 12
            Label { width: parent.width; text: Tr.s.clean_note; font.pixelSize: 12; color: Theme.faint; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.15 }
            NeonButton {
                width: parent.width
                kind: "solid"
                icon: "brush-cleaning"
                busy: Cleanup.busy === "clean"
                enabled: Cleanup.busy === "" && Cleanup.total > 0
                text: Cleanup.total > 0 ? Tr.f("clean_go", { size: Fmt.size(Cleanup.total) }) : Tr.s.clean_empty
                onClicked: Cleanup.binChecked ? win.confirm({ title: Tr.s.clean_bin_title, text: Tr.s.clean_bin_text, accept: Tr.s.do_it, danger: true, onAccept: function () { Cleanup.clean() } }) : Cleanup.clean()
            }
        }
    }
    Card {
        anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
        width: page.width - clean.width - page.gap
        padding: 14
        ListView {
            id: list
            anchors { fill: parent; rightMargin: -6 }
            clip: true
            model: Cleanup.items
            boundsBehavior: Flickable.StopAtBounds
            delegate: Item {
                id: item
                required property string key
                required property string icon
                required property real size
                required property int files
                required property bool checked
                required property string mode
                required property bool busy
                required property int index
                width: ListView.view.width - 6
                height: Math.max(46, list.height / Math.max(1, list.count))
                opacity: files > 0 || mode === "scan" ? 1 : 0.5
                Accessible.role: Accessible.CheckBox
                Accessible.name: Tr.s["clean_" + key]
                Accessible.checked: checked
                activeFocusOnTab: true
                Keys.onSpacePressed: Cleanup.toggle(key)
                Tick { id: tick; anchors { left: parent.left; leftMargin: 4; verticalCenter: parent.verticalCenter } checked: item.checked && !item.busy; focused: item.activeFocus }
                IconBox { id: pic; anchors { left: tick.right; leftMargin: 14; verticalCenter: parent.verticalCenter } icon: item.icon; tone: page.kinds[item.key] || Theme.accent; size: 32; lit: item.files > 0 }
                Column {
                    anchors { left: pic.right; leftMargin: 14; right: amount.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
                    spacing: 1
                    Label { width: parent.width; text: Tr.s["clean_" + item.key]; font.pixelSize: 13; font.weight: Font.Medium }
                    Label { width: parent.width; text: item.busy ? Tr.s.clean_in_use : Tr.s["clean_" + item.key + "_text"]; font.pixelSize: 12; color: item.busy ? Theme.warn : Theme.dim }
                }
                Label {
                    id: amount
                    anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter }
                    text: item.mode === "scan" ? "…" : Fmt.size(item.size)
                    font.family: Theme.display
                    font.pixelSize: 15
                    color: item.checked && item.files > 0 ? Theme.text : Theme.faint
                }
                Rectangle { visible: item.index < list.count - 1; anchors { left: pic.right; leftMargin: 14; right: parent.right; bottom: parent.bottom } height: 1; color: Theme.alpha(Theme.line, 0.6) }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: Cleanup.toggle(item.key) }
            }
        }
    }
}
