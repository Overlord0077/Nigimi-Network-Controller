import QtQuick
import "../components"

// Компьютер: полная оценка от 0 до 100, что в нём слабое и что менять первым.
Item {
    id: page
    readonly property bool done: Rating.state === "done"

    PageHead {
        id: head
        title: Tr.s.nav_pc
        text: page.done ? Rating.when : Tr.s.pc_text
        tabs: page.done ? [{ key: "parts", icon: "cpu", text: Tr.s.pc_tab_parts }, { key: "advice", icon: "trending-up", text: Tr.s.pc_tab_advice }, { key: "can", icon: "gamepad-2", text: Tr.s.pc_tab_can }] : []
        tab: App.pcTab
        onPicked: (key) => App.pcTab = key
        NeonButton { visible: page.done; kind: "quiet"; icon: "clipboard-copy"; onClicked: Rating.copyText(); HoverHandler { id: over1 } Tip { below: true; text: Tr.s.pc_copy_text; shown: over1.hovered } }
        NeonButton {
            visible: page.done; kind: "quiet"; icon: "image"
            onClicked: body.grabToImage((shot) => Rating.copyPicture(shot.image, Theme.bg), Qt.size(body.width * 2, body.height * 2))
            HoverHandler { id: over2 }
            Tip { below: true; text: Tr.s.pc_copy_picture; shown: over2.hovered }
        }
        NeonButton { visible: page.done; kind: "solid"; icon: "refresh-cw"; text: Tr.s.pc_again; onClicked: Rating.run() }
    }

    PcStart { visible: !page.done; anchors { left: parent.left; right: parent.right; top: head.bottom; bottom: parent.bottom } }

    Item {
        id: body
        visible: page.done
        anchors { left: parent.left; right: parent.right; top: head.bottom; topMargin: 8; bottom: parent.bottom }
        PcSummary { id: sum; anchors { left: parent.left; top: parent.top; bottom: parent.bottom } width: 292 }
        Loader {
            anchors { left: sum.right; leftMargin: 14; right: parent.right; top: parent.top; bottom: parent.bottom }
            source: !page.done ? "" : ({ advice: "PcAdvice.qml", can: "PcCan.qml" })[App.pcTab] || "PcParts.qml"
        }
    }
}
