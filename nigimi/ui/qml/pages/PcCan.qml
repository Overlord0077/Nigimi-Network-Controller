import QtQuick
import "../components"

// Что потянет: словами, без обещаний кадров.
Scroller {
    id: root
    spacing: 9
    Repeater {
        model: Rating.can
        Card {
            id: row
            required property var modelData
            readonly property int steps: ({ easy: 4, fine: 3, hard: 2, no: 1 })[modelData.level]
            readonly property color hue: ({ easy: Theme.ok, fine: Theme.fair, hard: Theme.warn, no: Theme.mute })[modelData.level]
            width: parent.width
            height: 64
            padding: 0
            radius: 13
            Column {
                anchors { left: parent.left; leftMargin: 16; right: bars.left; rightMargin: 14; verticalCenter: parent.verticalCenter }
                spacing: 3
                Label { width: parent.width; text: row.modelData.title; strong: true; font.pixelSize: 14 }
                Label { width: parent.width; text: row.modelData.text; font.pixelSize: 12; color: Theme.dim }
            }
            Row {
                id: bars
                anchors { right: words.left; rightMargin: 14; verticalCenter: parent.verticalCenter }
                spacing: 4
                Repeater { model: 4; Rectangle { required property int index; width: 9; height: 24; radius: 3; color: index < row.steps ? row.hue : Theme.alpha(Theme.lineHi, 0.35) } }
            }
            Column {
                id: words
                anchors { right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter }
                width: 176
                spacing: 3
                Label { width: parent.width; text: row.modelData.word; strong: true; font.pixelSize: 14; color: row.hue }
                Label { width: parent.width; visible: text !== ""; text: row.modelData.lack; font.pixelSize: 11; color: Theme.dim; wrapMode: Text.WordWrap; maximumLineCount: 2 }
            }
        }
    }
    Label { width: parent.width; text: Tr.s.pc_can_note; color: Theme.faint; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone }
}
