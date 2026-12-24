import QtQuick
import "../components"

// Общая оценка, ранг и баллы всех частей. Щелчок по части открывает её подробности.
Card {
    id: root
    readonly property bool tight: height < 570
    readonly property color tint: Theme.grade(Rating.overall)
    readonly property var metals: ({ copper: "#d98a5b", iron: "#a9b3c4", silver: "#dfe6f2", gold: "#ffcf57", platinum: "#d5f2ff", mithril: "#7fd6ff", orichalcum: "#ff9f6e", adamantite: "#b07bff" })
    readonly property color metal: metals[Rating.rank] || Theme.dim
    padding: 16
    active: true
    tone: tint
    tone2: Theme.accent2

    Column {
        id: top
        anchors { left: parent.left; right: parent.right; top: parent.top }
        spacing: root.tight ? 7 : 11
        Row {
            width: parent.width
            spacing: 14
            Gauge {
                width: root.tight ? 104 : 124; height: width
                thickness: 9
                value: Rating.overall / 100
                colorA: root.tint
                colorB: Theme.mix(root.tint, Theme.accent, 0.35)
                Column {
                    anchors.centerIn: parent
                    spacing: -4
                    Heading { anchors.horizontalCenter: parent.horizontalCenter; text: Rating.overall; font.pixelSize: root.tight ? 36 : 44; font.weight: Font.Bold }
                    Label { anchors.horizontalCenter: parent.horizontalCenter; text: Tr.s.pc_of; font.pixelSize: 11; color: Theme.dim }
                }
            }
            Column {
                width: parent.width - parent.children[0].width - 14
                anchors.verticalCenter: parent.verticalCenter
                spacing: 7
                Rectangle {  // жетон авантюриста
                    anchors.left: parent.left
                    width: Math.min(parent.width, plate.implicitWidth + 30)
                    height: 30
                    radius: 6
                    border.width: 1
                    border.color: Theme.alpha(root.metal, 0.9)
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: Theme.alpha(root.metal, 0.42) }
                        GradientStop { position: 0.5; color: Theme.alpha(root.metal, 0.16) }
                        GradientStop { position: 1; color: Theme.alpha(root.metal, 0.34) }
                    }
                    Rectangle { anchors { left: parent.left; leftMargin: 7; verticalCenter: parent.verticalCenter } width: 5; height: 5; radius: 2.5; color: Theme.bg; border.width: 1; border.color: root.metal }
                    Heading { id: plate; anchors { left: parent.left; leftMargin: 18; right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter } text: Tr.s["pc_rank_" + Rating.rank] || ""; font.pixelSize: 15; color: Theme.mix(root.metal, Qt.color("#ffffff"), 0.35); fontSizeMode: Text.HorizontalFit; minimumPixelSize: 10 }
                }
                Label { width: parent.width; text: Tr.s.pc_tower; font.pixelSize: 11; color: Theme.dim }
                Heading { width: parent.width; text: Rating.tower; font.pixelSize: 20; color: Theme.grade(Rating.tower); height: 18 }
            }
        }
        Label { width: parent.width; text: Rating.summary; strong: true; font.pixelSize: 14; wrapMode: Text.WordWrap; maximumLineCount: 2 }
        Label { width: parent.width; text: Rating.weakest; font.pixelSize: 12; color: Theme.dim; wrapMode: Text.WordWrap; maximumLineCount: 3; lineHeight: 1.15 }
        Label { visible: Rating.change !== 0; width: parent.width; text: Tr.f("pc_since", { n: (Rating.change > 0 ? "+" : "−") + Math.abs(Rating.change) }); font.pixelSize: 12; strong: true; color: Rating.change > 0 ? Theme.ok : Theme.mute }
    }

    Column {
        id: list
        readonly property real cell: Math.max(24, Math.min(34, (root.height - 32 - top.height - 12) / 9))
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        Repeater {
            model: Rating.parts
            Item {
                id: row
                required property string key
                required property string icon_
                required property string title
                required property int score
                required property int change
                readonly property bool chosen: Rating.picked === key && App.pcTab === "parts"
                readonly property color tint: Theme.grade(score)
                width: list.width
                height: list.cell
                activeFocusOnTab: true
                Accessible.role: Accessible.Button
                Accessible.name: title + " " + score
                Keys.onReturnPressed: press()
                Keys.onSpacePressed: press()
                function press() { Rating.pick(key); App.pcTab = "parts" }
                Rectangle { anchors { fill: parent; leftMargin: -8; rightMargin: -8; topMargin: 1; bottomMargin: 1 } radius: 8; color: Theme.alpha(row.tint, row.chosen ? 0.16 : (area.containsMouse || row.activeFocus ? 0.08 : 0)); border.width: row.chosen ? 1 : 0; border.color: Theme.alpha(row.tint, 0.55) }
                Icon { id: sign; anchors { left: parent.left; verticalCenter: parent.verticalCenter } name: row.icon_; size: 16; weight: 2; color: row.tint }
                Label { id: word; anchors { left: sign.right; leftMargin: 10; verticalCenter: parent.verticalCenter } width: 108; text: row.title; font.pixelSize: 13; color: row.chosen ? Theme.text : Theme.dim }
                Meter { anchors { left: word.right; leftMargin: 6; right: mark.left; rightMargin: 10; verticalCenter: parent.verticalCenter } height: 5; value: Math.max(0, row.score) / 100; tone: row.tint }
                Heading { id: mark; anchors { right: parent.right; verticalCenter: parent.verticalCenter } width: 26; horizontalAlignment: Text.AlignRight; text: row.score < 0 ? "?" : row.score; font.pixelSize: 14; color: row.tint }
                MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: row.press() }
            }
        }
    }
}
