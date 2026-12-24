import QtQuick
import "../components"

// Рисунок компьютера и подробности выбранной части под ним.
Item {
    id: root
    readonly property var one: Rating.detail
    readonly property color tint: Theme.grade(one.score === undefined ? -1 : one.score)

    Card {
        id: picture
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: Math.round(parent.height * 0.49)
        padding: 14
        PcScene {
            anchors.fill: parent
            live: true
            scores: Rating.scores
            sticks: Rating.sticks
            picked: Rating.picked
            onChosen: (key) => Rating.pick(key)
        }
    }

    Card {
        anchors { left: parent.left; right: parent.right; top: picture.bottom; topMargin: 12; bottom: parent.bottom }
        padding: 0
        Scroller {
            id: scroll
            property string shown: ""
            anchors { fill: parent; margins: 16; rightMargin: 8 }
            spacing: 12
            Item {
                width: parent.width
                height: 44
                IconBox { id: box; anchors { left: parent.left; verticalCenter: parent.verticalCenter } icon: root.one.icon || ""; tone: root.tint; size: 42 }
                Column {
                    anchors { left: box.right; leftMargin: 13; right: mark.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
                    spacing: 1
                    Label { width: parent.width; text: (root.one.title || "") + " · " + Tr.f("pc_weight", { n: root.one.weight }); font.pixelSize: 12; color: Theme.dim }
                    Heading { width: parent.width; text: root.one.name || (root.one.score < 0 ? Tr.s.pc_unseen : root.one.title); font.pixelSize: 18; elide: Text.ElideRight }
                }
                Heading { id: mark; anchors { right: parent.right; verticalCenter: parent.verticalCenter } text: root.one.score < 0 ? "?" : root.one.score; font.pixelSize: 34; font.weight: Font.Bold; color: root.tint }
            }
            Repeater {  // что на это повлияло
                model: root.one.notes
                Row {
                    required property var modelData
                    readonly property color hue: ({ bad: Theme.mute, warn: Theme.warn, good: Theme.ok })[modelData.tone] || Theme.accent
                    width: parent.width
                    spacing: 10
                    Icon { y: 1; name: modelData.tone === "tip" ? "info" : "triangle-alert"; size: 16; weight: 2; color: hue }
                    Label { width: parent.width - 26; text: modelData.text; font.pixelSize: 13; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.15 }
                }
            }
            Grid {
                width: parent.width
                columns: root.one.key === "disk" ? 1 : 2  // имена дисков длинные
                columnSpacing: 28
                rowSpacing: 7
                visible: root.one.lines !== undefined && root.one.lines.length > 0
                Repeater {
                    model: root.one.lines
                    Item {
                        required property var modelData
                        width: root.one.key === "disk" ? scroll.width - 14 : (scroll.width - 14 - 28) / 2
                        height: 19
                        Label { id: name; anchors { left: parent.left; verticalCenter: parent.verticalCenter } width: Math.min(implicitWidth, parent.width - value.width - 10); text: modelData.label; font.pixelSize: 12; color: Theme.dim }
                        Label { id: value; anchors { right: parent.right; verticalCenter: parent.verticalCenter } width: Math.min(implicitWidth, parent.width * 0.66); text: modelData.value; font.pixelSize: 12; strong: true }
                    }
                }
            }
            Column {  // сравнение с игроками Steam
                visible: root.one.shareText !== undefined && root.one.shareText !== ""
                width: parent.width
                spacing: 6
                Row {
                    width: parent.width
                    height: 10
                    spacing: 3
                    Repeater {
                        model: root.one.share
                        Rectangle {
                            required property int index
                            required property var modelData
                            visible: modelData > 0
                            width: Math.max(4, (scroll.width - 20) * modelData / 100)
                            height: 10
                            radius: 3
                            color: index === 1 ? root.tint : Theme.alpha(index === 0 ? root.tint : Theme.lineHi, index === 0 ? 0.32 : 0.55)
                        }
                    }
                }
                Label { width: parent.width; text: root.one.shareText || ""; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                Label { width: parent.width; text: Tr.s.pc_steam; font.pixelSize: 11; color: Theme.faint }
            }
            Label { width: parent.width; text: root.one.about || ""; font.pixelSize: 12; color: Theme.faint; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.2 }
        }
        Connections { target: Rating; function onChanged() { if (scroll.shown !== Rating.picked) { scroll.shown = Rating.picked; scroll.contentY = 0 } } }
    }
}
