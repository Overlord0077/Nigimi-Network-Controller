import QtQuick
import "../components"

// Запись: снимает игру, программу или экран, помнит последние минуты и хранит снятое.
Item {
    PageHead {
        id: head
        title: Tr.s.nav_video
        text: Tr.s.vid_text
        tabs: [{ key: "film", icon: "video", text: Tr.s.vid_tab_film }, { key: "list", icon: "film", text: Tr.s.vid_tab_list }, { key: "setup", icon: "settings", text: Tr.s.vid_tab_setup }]
        tab: App.videoTab
        onPicked: (key) => App.videoTab = key
        Chip {
            anchors.verticalCenter: parent.verticalCenter
            visible: Video.state !== "off"
            icon: "video"
            tone: Video.state === "film" ? Theme.ok : (Video.state === "keep" ? Theme.fair : Theme.dim)
            text: Video.state === "keep" ? Tr.f("vid_kept", { time: Fmt.clock(Video.kept) }) : (Tr.s["vid_" + Video.state] || "") + (Video.state === "film" ? " " + Fmt.clock(Video.length) : "")
        }
    }
    Loader {
        anchors { left: parent.left; right: parent.right; top: head.bottom; topMargin: 8; bottom: parent.bottom }
        source: ({ "list": "VideoList.qml", "setup": "VideoSetup.qml" })[App.videoTab] || "VideoFilm.qml"
    }
}
