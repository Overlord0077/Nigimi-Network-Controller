import QtQuick
import "../components"

// Всё, что Нигими изменила в Windows, с кнопкой «вернуть» у каждой строки.
Item {
    id: page
    PageHead {
        id: head
        title: Tr.s.nav_rollback
        text: Tr.s.rb_text
        NeonButton { icon: "shield-check"; busy: Tools.pointBusy; text: Tr.s.tool_restore_point; onClicked: Tools.run("restore_point") }
        NeonButton {
            kind: Journal.activeCount > 0 ? "solid" : "outline"
            tone: Theme.warn
            icon: "undo-2"
            busy: Journal.busy
            enabled: Journal.activeCount > 0 && !Journal.busy
            text: Tr.s.rb_undo_all
            onClicked: win.confirm({ title: Tr.s.rb_ask, text: Tr.f("rb_ask_text", { n: Journal.activeCount }), accept: Tr.s.rb_undo_all, onAccept: function () { Journal.revertAll() } })
        }
    }
    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: head.bottom; topMargin: 6; bottom: parent.bottom; leftMargin: -12; rightMargin: -14 }
        leftMargin: 12; rightMargin: 14; topMargin: 8; bottomMargin: 8
        clip: true
        spacing: 10
        boundsBehavior: Flickable.StopAtBounds
        model: Journal.items
        delegate: Card {
            id: row
            required property string id_
            required property string kind
            required property string icon
            required property string title
            required property string detail
            required property string when
            required property bool active_
            required property bool busy
            width: ListView.view.width - 26
            height: 62
            padding: 0
            radius: 14
            hoverable: active_
            opacity: active_ ? 1 : 0.62
            IconBox { id: box; anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter } size: 36; icon: row.icon; lit: row.active_ }
            Column {
                anchors { left: box.right; leftMargin: 14; right: moment.left; rightMargin: 14; verticalCenter: parent.verticalCenter }
                spacing: 2
                Label { width: parent.width; text: row.title; font.weight: Font.DemiBold }
                Label { width: parent.width; text: row.detail; font.pixelSize: 12; color: Theme.dim }
            }
            Label { id: moment; anchors { right: side.left; rightMargin: 18; verticalCenter: parent.verticalCenter } text: row.when; font.family: Theme.display; font.pixelSize: 13; color: Theme.faint }
            Item {
                id: side
                anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                width: 126; height: 34
                NeonButton { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; visible: row.active_ && row.kind !== "session"; compact: true; icon: "undo-2"; busy: row.busy; enabled: !row.busy && !Journal.busy; text: Tr.s.rb_undo; onClicked: Journal.revert(row.id_) }
                Chip { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; visible: row.active_ && row.kind === "session"; tone: Theme.ok; icon: "swords"; text: Tr.s.rb_now }
                Chip { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; visible: !row.active_; tone: Theme.dim; icon: "check"; text: Tr.s.rb_returned }
            }
        }
    }
    Empty { anchors.centerIn: parent; visible: list.count === 0; icon: "history"; title: Tr.s.rb_empty; text: Tr.s.rb_empty_text }
}
