import QtQuick

// Один звук будущего видео: писать ли его, насколько громко и что слышно прямо сейчас.
Item {
    id: root
    property string part: ""
    property string icon: ""
    property string title: ""
    property string tip: ""
    property color tone: Theme.accent
    readonly property bool on: Video.parts.indexOf(part) >= 0
    readonly property real level: Video.levels[part] === undefined ? 1 : Video.levels[part]
    width: parent ? parent.width : 0
    height: 44

    IconBox { id: box; anchors { left: parent.left; verticalCenter: parent.verticalCenter } icon: root.icon; tone: root.tone; lit: root.on; size: 34 }
    Item {
        id: words
        anchors { left: box.right; leftMargin: 12; right: flip.left; rightMargin: 14; top: parent.top; topMargin: 2 }
        height: 18
        Label { anchors { left: parent.left; right: much.left; rightMargin: 8; verticalCenter: parent.verticalCenter } text: root.title; font.pixelSize: 13; font.weight: Font.Medium; color: root.on ? Theme.text : Theme.dim }
        Label { id: much; anchors { right: parent.right; verticalCenter: parent.verticalCenter } text: root.on ? Fmt.percent(root.level * 100) : "–"; font.pixelSize: 12; strong: true; color: root.level > 1 && root.on ? Theme.warn : Theme.dim }
        HoverHandler { id: over }
        Tip { text: root.tip; shown: over.hovered }
    }
    NeonSlider {
        anchors { left: words.left; right: words.right; bottom: parent.bottom; bottomMargin: -3 }
        height: 26
        from: 0; to: 2
        value: root.level
        enabled: root.on
        tone: root.level > 1 ? Theme.warn : root.tone
        heard: Math.min(1, Math.sqrt(Video.loud[root.part] || 0) * 1.1)
        Accessible.name: root.title
        onMoved: Video.setLevel(root.part, Math.abs(value - 1) < 0.04 ? 1 : value)
    }
    NeonSwitch { id: flip; anchors { right: parent.right; verticalCenter: parent.verticalCenter } checked: root.on; tone: root.tone; label: root.title; onToggled: (v) => Video.setPart(root.part, v) }
}
