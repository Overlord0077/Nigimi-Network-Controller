import QtQuick
import "../components"

// Утилиты и автозагрузка.
Item {
    PageHead {
        id: head
        title: Tr.s.nav_tools
        text: App.toolsTab === "startup" ? Tr.s.start_text : Tr.s.tools_text
        tabs: [{ key: "tools", icon: "wrench", text: Tr.s.tools_tab }, { key: "startup", icon: "rocket", text: Tr.s.start_tab }]
        tab: App.toolsTab
        onPicked: (key) => App.toolsTab = key
    }
    Loader {
        anchors { left: parent.left; right: parent.right; top: head.bottom; topMargin: 8; bottom: parent.bottom }
        source: App.toolsTab === "startup" ? "StartupList.qml" : "ToolsActions.qml"
    }
}
