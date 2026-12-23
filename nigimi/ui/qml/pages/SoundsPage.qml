import QtQuick
import QtQuick.Window
import "../components"

// Саундпад: звук по клавише слышат все, кто слышит тебя в голосовом чате.
Item {
    id: page
    readonly property bool live: Window.window !== null && Window.window.visible && Window.window.visibility !== Window.Minimized
    onLiveChanged: Sounds.look(live)
    Component.onCompleted: Sounds.look(live)
    Component.onDestruction: { Sounds.look(false); Sounds.search("") }
    readonly property bool made: Mic.state === "on" || Mic.state === "off"
    readonly property bool fine: Mic.state === "on" && Mic.linked

    PageHead {
        id: head
        title: Tr.s.nav_sounds
        text: Tr.s.snd_text
        tabs: [{ key: "list", icon: "music", text: Tr.s.snd_tab_list }, { key: "setup", icon: "mic", text: Tr.s.snd_tab_setup }]
        tab: App.soundsTab
        onPicked: (key) => App.soundsTab = key
        Chip {
            anchors.verticalCenter: parent.verticalCenter
            visible: page.made
            icon: page.fine ? "mic" : "mic-off"
            tone: page.fine ? Theme.ok : (Mic.state === "on" ? Theme.warn : Theme.dim)
            text: Mic.state === "off" ? Tr.s.snd_off : (Mic.linked ? Tr.s.snd_on : (Mic.lost ? Tr.s.snd_unplugged : Tr.s.snd_unlinked))
        }
        NeonButton { visible: Mic.state === "on" && !Mic.linked && !Mic.lost; compact: true; anchors.verticalCenter: parent.verticalCenter; busy: Mic.busy !== ""; text: Tr.s.snd_relink; onClicked: Mic.setup() }
        NeonSwitch { visible: page.made; anchors.verticalCenter: parent.verticalCenter; checked: Mic.state === "on"; busy: Mic.busy !== ""; label: Tr.s.nav_sounds; onToggled: (v) => Mic.setOn(v) }
    }
    Loader {
        anchors { left: parent.left; right: parent.right; top: head.bottom; topMargin: 8; bottom: parent.bottom }
        source: App.soundsTab === "setup" ? "SoundSetup.qml" : "SoundList.qml"
    }
}
