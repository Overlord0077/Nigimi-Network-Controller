import QtQuick

// Что играет сейчас, что будет дальше и как громко: отдельно для других и для себя.
Card {
    id: root
    readonly property bool busy: Sounds.current !== ""
    readonly property bool ready: busy || Sounds.shown > 0
    readonly property bool shared: Mic.state === "on"
    height: 116
    padding: 16
    active: busy

    Item {
        id: now
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 30
        Label { id: name; anchors { left: parent.left; verticalCenter: parent.verticalCenter } width: parent.width * 0.34; text: root.busy ? Sounds.title : Tr.s.snd_idle; strong: root.busy; color: root.busy ? Theme.text : Theme.dim }
        NeonSlider {
            id: line
            anchors { left: name.right; leftMargin: 14; right: time.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
            enabled: root.busy
            from: 0
            to: Math.max(0.1, Sounds.length)
            Binding on value { when: !line.pressed; value: Sounds.at }
            onPressedChanged: if (!pressed) Sounds.seek(value)
            onMoved: if (!pressed) Sounds.seek(value)
        }
        Label { id: time; anchors { right: parent.right; verticalCenter: parent.verticalCenter } width: 88; horizontalAlignment: Text.AlignRight; text: root.busy ? Fmt.clock(line.pressed ? line.value : Sounds.at) + " / " + Fmt.clock(Sounds.length) : ""; color: Theme.dim; font.pixelSize: 12 }
    }
    Item {
        id: buttons
        anchors { left: parent.left; bottom: parent.bottom }
        width: keys.width
        height: keys.height
        Row {
            id: keys
            LayoutMirroring.enabled: false  // «назад» слева и «дальше» справа на любом языке
            spacing: 6
            NeonButton { width: 38; height: 40; kind: "quiet"; enabled: root.ready; icon: "skip-back"; Accessible.name: Tr.s.snd_prev; onClicked: Sounds.previous() }
            NeonButton { width: 50; height: 40; kind: "solid"; enabled: root.ready; icon: root.busy && !Sounds.paused ? "pause" : "play"; Accessible.name: Tr.s.snd_pause; onClicked: Sounds.toggle() }
            NeonButton { width: 38; height: 40; kind: "quiet"; enabled: root.ready; icon: "skip-forward"; Accessible.name: Tr.s.snd_next; onClicked: Sounds.next() }
            NeonButton { width: 38; height: 40; kind: "quiet"; enabled: root.busy; icon: "square"; tone: Theme.mute; Accessible.name: Tr.s.snd_stop; onClicked: Sounds.stop() }
        }
    }
    Segmented {
        anchors { left: buttons.right; leftMargin: 18; verticalCenter: buttons.verticalCenter }
        cell: 40
        value: Sounds.repeat
        options: [{ key: "off", icon: "arrow-right-to-line", tip: Tr.s.snd_once }, { key: "one", icon: "repeat-1", tip: Tr.s.snd_repeat },
                  { key: "list", icon: "list-music", tip: Tr.s.snd_list }, { key: "mix", icon: "shuffle", tip: Tr.s.snd_mix }]
        onPicked: (key) => Sounds.setRepeat(key)
    }
    Row {
        id: sides
        anchors { right: parent.right; bottom: parent.bottom; bottomMargin: -6 }
        spacing: 22
        Repeater {
            model: [{ key: "them", icon: "users", most: 2 }, { key: "me", icon: "headphones", most: 1 }]
            Item {
                id: side
                required property var modelData
                readonly property bool them: modelData.key === "them"
                readonly property bool muted: them && !root.shared
                readonly property real level: them ? Sounds.them : Sounds.me
                readonly property color tone: muted ? Theme.faint : (level > 1 ? Theme.warn : (them ? Theme.accent : Theme.accent2))
                width: 176
                height: 48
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
