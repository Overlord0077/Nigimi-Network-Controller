import QtQuick

// Что играет сейчас и как громко: отдельно для других и для себя.
Card {
    id: root
    readonly property bool busy: Sounds.current !== ""
    readonly property bool shared: Mic.state === "on"
    height: 88
    padding: 16
    active: busy

    Row {
        id: buttons
        anchors { left: parent.left; verticalCenter: parent.verticalCenter }
        spacing: 8
        NeonButton { width: 48; height: 44; kind: "solid"; enabled: root.busy; icon: root.busy && !Sounds.paused ? "pause" : "play"; Accessible.name: Tr.s.snd_pause; onClicked: Sounds.toggle() }
        NeonButton { width: 44; height: 44; enabled: root.busy; icon: "square"; tone: Theme.mute; Accessible.name: Tr.s.snd_stop; onClicked: Sounds.stop() }
    }
    Item {
        id: now
        anchors { left: buttons.right; leftMargin: 18; right: sides.left; rightMargin: 26; verticalCenter: parent.verticalCenter }
        height: 52
        Label { id: name; anchors { left: parent.left; right: time.left; rightMargin: 12; top: parent.top } text: root.busy ? Sounds.title : Tr.s.snd_idle; strong: root.busy; color: root.busy ? Theme.text : Theme.dim }
        Label { id: time; anchors { right: parent.right; baseline: name.baseline } visible: root.busy; text: Fmt.clock(line.pressed ? line.value : Sounds.at) + " / " + Fmt.clock(Sounds.length); color: Theme.dim; font.pixelSize: 12 }
        NeonSlider {
            id: line
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: -6; rightMargin: -6 }
            enabled: root.busy
            from: 0
            to: Math.max(0.1, Sounds.length)
            Binding on value { when: !line.pressed; value: Sounds.at }
            onPressedChanged: if (!pressed) Sounds.seek(value)
            onMoved: if (!pressed) Sounds.seek(value)
        }
    }
    Row {
        id: sides
        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
        spacing: 22
        Repeater {
            model: [{ key: "them", icon: "users", most: 2 }, { key: "me", icon: "headphones", most: 1 }]
            Item {
                id: side
                required property var modelData
                readonly property bool them: modelData.key === "them"
                readonly property bool muted: them && !root.shared
                readonly property real level: them ? Sounds.them : Sounds.me
                readonly property color tone: muted ? Theme.faint : (level > 1 ? Theme.warn : Theme.accent)
                width: 164
                height: 52
                Icon { id: pic; anchors { left: parent.left; verticalCenter: words.verticalCenter } name: side.modelData.icon; size: 15; color: side.tone }
                Label { id: words; anchors { left: pic.right; leftMargin: 7; right: side.muted ? parent.right : share.left; rightMargin: side.muted ? 0 : 6; top: parent.top } text: side.muted ? Tr.s.snd_them_off : Tr.s["snd_" + side.modelData.key]; color: side.muted ? (root.busy ? Theme.warn : Theme.faint) : Theme.dim; font.pixelSize: 12 }
                Label { id: share; visible: !side.muted; anchors { right: parent.right; baseline: words.baseline } text: Fmt.percent(side.level * 100); font.pixelSize: 12; strong: true; color: side.tone }
                NeonSlider {
                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: -6; rightMargin: -6 }
                    from: 0
                    to: side.modelData.most
                    value: side.level
                    tone: side.tone
                    onMoved: side.them ? Sounds.setThem(value) : Sounds.setMe(value)
                }
            }
        }
    }
}
