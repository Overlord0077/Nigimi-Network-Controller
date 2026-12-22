import QtQuick

// Короткие сообщения в углу: что получилось, что нет.
Column {
    id: root
    spacing: 10
    width: 380
    ListModel { id: items }
    property int serial: 0
    function push(kind, text) {
        for (var i = 0; i < items.count; i++) if (items.get(i).text === text) items.remove(i--)
        items.append({ kind: kind, text: text, uid: ++serial })
        if (items.count > 4) items.remove(0)
    }
    Connections {
        target: App
        ignoreUnknownSignals: true
        function onToast(kind, text) { root.push(kind, text) }
    }
    add: Transition { NumberAnimation { properties: "opacity"; from: 0; to: 1; duration: 200 } NumberAnimation { property: "x"; from: 40; to: 0; duration: 260; easing.type: Easing.OutCubic } }
    move: Transition { NumberAnimation { property: "y"; duration: 220; easing.type: Easing.OutCubic } }
    Repeater {
        model: items
        Item {
            id: toast
            required property int index
            required property string kind
            required property string text
            required property int uid
            readonly property color tone: kind === "ok" ? Theme.ok : (kind === "bad" ? Theme.mute : (kind === "warn" ? Theme.warn : Theme.accent))
            width: root.width
            height: Math.max(52, words.implicitHeight + 28)
            NeonRect { anchors.fill: parent; radius: 14; stroke: 1.2; colorA: toast.tone; colorB: toast.tone; fillA: "#f40d111c"; glow: 0.30; spread: 10 }
            Icon { id: sign; anchors { left: parent.left; leftMargin: 16; verticalCenter: parent.verticalCenter } size: 19; color: toast.tone; name: toast.kind === "ok" ? "circle-check" : (toast.kind === "bad" ? "circle-x" : (toast.kind === "warn" ? "triangle-alert" : "info")) }
            Label { id: words; anchors { left: sign.right; leftMargin: 12; right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter } text: toast.text; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: 13 }
            Timer { interval: 3200 + toast.text.length * 45; running: !hold.hovered; onTriggered: items.remove(toast.index) }
            HoverHandler { id: hold }
            TapHandler { onTapped: items.remove(toast.index) }
        }
    }
}
