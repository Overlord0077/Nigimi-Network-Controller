import QtQuick
import "../components"

// Проверка: что мешает играм и что с этим сделать, и кто занял память.
Item {
    PageHead {
        id: head
        title: Tr.s.nav_check
        text: App.checkTab === "memory" ? Tr.s.mem_text : Tr.s.chk_text
        tabs: [{ key: "check", icon: "stethoscope", text: Tr.s.chk_tab }, { key: "memory", icon: "memory-stick", text: Tr.s.mem_tab }]
        tab: App.checkTab
        onPicked: (key) => App.checkTab = key
        NeonButton { visible: App.checkTab === "memory"; kind: "quiet"; icon: "refresh-cw"; text: Tr.s.mem_refresh; onClicked: Check.refreshMemory() }
        NeonButton { visible: App.checkTab === "check" && Check.state !== "idle"; kind: "solid"; icon: "refresh-cw"; busy: Check.state === "running"; enabled: Check.state !== "running"; text: Tr.s.chk_again; onClicked: Check.run() }
    }
    Loader {
        anchors { left: parent.left; right: parent.right; top: head.bottom; topMargin: 8; bottom: parent.bottom }
        source: App.checkTab === "memory" ? "CheckMemory.qml" : "CheckList.qml"
    }
}
