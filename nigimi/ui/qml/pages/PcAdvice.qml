import QtQuick
import "../components"

// Что улучшить: сначала бесплатное, потом покупки по силе влияния.
Scroller {
    id: root
    spacing: 9
    pad: 0
    component Line: Card {
        id: line
        property string icon: ""
        property string title: ""
        property string text: ""
        property string part: ""
        property color hue: Theme.accent
        property int gain: 0
        width: parent ? parent.width : 0
        height: Math.max(58, words.implicitHeight + 24)
        padding: 0
        radius: 13
        hoverable: true
        tone: hue
        tone2: hue
        IconBox { id: box; anchors { left: parent.left; leftMargin: 13; verticalCenter: parent.verticalCenter } icon: line.icon; tone: line.hue; size: 36 }
        Column {
            id: words
            anchors { left: box.right; leftMargin: 13; right: up.visible ? up.left : parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
            spacing: 3
            Label { width: parent.width; text: line.title; font.pixelSize: line.text === "" ? 13 : 14; strong: line.text !== ""; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.12 }
            Label { width: parent.width; visible: line.text !== ""; text: line.text; font.pixelSize: 12; color: Theme.dim; wrapMode: Text.WordWrap; elide: Text.ElideNone }
        }
        Chip { id: up; visible: line.gain > 0; anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter } icon: "trending-up"; tone: line.hue; text: Tr.f("pc_gain", { n: line.gain }) }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { Rating.pick(line.part); App.pcTab = "parts" } }
    }
    Heading { text: Tr.s.pc_free_title; font.pixelSize: 17 }
    Label { visible: Rating.free.length === 0; width: parent.width; text: Tr.s.pc_free_none; color: Theme.dim; font.pixelSize: 13 }
    Repeater { model: Rating.free; Line { required property var modelData; icon: modelData.icon; title: modelData.text; part: modelData.part; hue: Theme.ok } }
    Item { width: 1; height: 6 }
    Heading { text: Tr.s.pc_buy_title; font.pixelSize: 17 }
    Label { width: parent.width; text: Rating.advice.length === 0 ? Tr.s.pc_buy_none : Tr.s.pc_buy_note; color: Theme.dim; font.pixelSize: 13; wrapMode: Text.WordWrap; elide: Text.ElideNone }
    Repeater { model: Rating.advice; Line { required property var modelData; icon: modelData.icon; title: modelData.title; text: modelData.text; part: modelData.part; gain: modelData.gain } }
}
