import QtQuick

// Итог дела, который остаётся на странице: что вышло, что нет и почему.
Item {
    id: root
    property string kind: "info"
    property string text: ""
    property bool busy: false
    readonly property color tone: kind === "ok" ? Theme.ok : (kind === "bad" ? Theme.mute : (kind === "warn" ? Theme.warn : Theme.accent))
    visible: text !== ""
    height: visible ? Math.max(46, words.implicitHeight + 24) : 0
    Accessible.role: Accessible.StaticText
    Accessible.name: text
    Rectangle {
        anchors.fill: parent
        radius: 13
        color: Theme.alpha(root.tone, 0.10)
        border.width: 1
        border.color: Theme.alpha(root.tone, 0.34)
    }
    Icon {
        id: sign
        anchors { left: parent.left; leftMargin: 16; verticalCenter: parent.verticalCenter }
        size: 19
        weight: 2
        color: root.tone
        name: root.busy ? "loader-circle" : (root.kind === "ok" ? "circle-check" : (root.kind === "bad" ? "circle-x" : (root.kind === "warn" ? "triangle-alert" : "info")))
        RotationAnimation on rotation { running: root.busy && root.visible; onStopped: sign.rotation = 0; loops: Animation.Infinite; from: 0; to: 360; duration: 900 }
    }
    Label {
        id: words
        anchors { left: sign.right; leftMargin: 13; right: parent.right; rightMargin: 18; verticalCenter: parent.verticalCenter }
        text: root.text
        font.pixelSize: 13
        wrapMode: Text.WordWrap
        elide: Text.ElideNone
        lineHeight: 1.15
    }
}
