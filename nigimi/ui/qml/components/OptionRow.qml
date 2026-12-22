import QtQuick

// Строка настройки: иконка, название, пояснение и то, чем её меняют.
Item {
    id: root
    property string icon: ""
    property string title: ""
    property string text: ""
    property color tone: Theme.accent
    property bool lit: true
    property bool divider: true
    default property alias control: slot.data
    width: parent ? parent.width : 0
    height: Math.max(58, words.implicitHeight + 22)
    opacity: enabled ? 1 : 0.5

    IconBox { id: box; visible: root.icon !== ""; anchors { left: parent.left; verticalCenter: parent.verticalCenter } icon: root.icon; tone: root.tone; lit: root.lit; size: 36 }
    Column {
        id: words
        anchors { left: box.visible ? box.right : parent.left; leftMargin: box.visible ? 14 : 0; right: slot.left; rightMargin: 18; verticalCenter: parent.verticalCenter }
        spacing: 3
        Label { width: parent.width; text: root.title; font.weight: Font.Medium; wrapMode: Text.WordWrap; maximumLineCount: 2 }
        Label { width: parent.width; visible: root.text !== ""; text: root.text; color: Theme.dim; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.15 }
    }
    Row {
        id: slot
        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
        spacing: 10
    }
    Rectangle { visible: root.divider; anchors { left: words.left; right: parent.right; bottom: parent.bottom } height: 1; color: Theme.alpha(Theme.line, 0.7) }
}
