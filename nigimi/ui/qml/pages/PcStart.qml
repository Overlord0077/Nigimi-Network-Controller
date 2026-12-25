import QtQuick
import "../components"

// До первой оценки и пока она идёт: нарисованный компьютер, а рядом кнопка или ход дела.
Item {
    id: root
    readonly property bool running: Rating.state === "running"

    Item {
        anchors { left: parent.left; leftMargin: 6; right: side.left; rightMargin: 36; verticalCenter: parent.verticalCenter }
        height: Math.min(parent.height - 20, width * 0.58)
        PcScene {
            anchors.fill: parent
            scanning: root.running
            stage: ({ one: "cpu", all: "cpu", memory: "ram", drives: "disk" })[Rating.stage] || Rating.stage
            opacity: root.running ? 1 : 0.9
        }
    }

    Item {
        id: side
        anchors { right: parent.right; rightMargin: 6; top: parent.top; bottom: parent.bottom }
        width: 330

        Column {
            visible: !root.running
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
            spacing: 16
            Heading { width: parent.width; text: Tr.s.pc_start_title; font.pixelSize: 24; wrapMode: Text.WordWrap }
            Label { width: parent.width; text: Tr.s.pc_start_text; color: Theme.dim; font.pixelSize: 13; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.25 }
            Repeater {
                model: [["scan-search", "pc_start_look"], ["gauge", "pc_start_measure"], ["trending-up", "pc_start_tell"]]
                Item {
                    required property var modelData
                    required property int index
                    width: side.width
                    height: 34
                    IconBox { id: box; anchors { left: parent.left; verticalCenter: parent.verticalCenter } icon: modelData[0]; tone: Theme.turn(index); size: 32 }
                    Label { anchors { left: box.right; leftMargin: 12; right: parent.right; verticalCenter: parent.verticalCenter } text: Tr.s[modelData[1]]; font.pixelSize: 13; wrapMode: Text.WordWrap; maximumLineCount: 2 }
                }
            }
            NeonButton { anchors.left: parent.left; kind: "solid"; icon: "gauge"; text: Tr.s.pc_start; onClicked: Rating.run() }
            Label { width: parent.width; text: Tr.s.pc_start_note; color: Theme.faint; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.2 }
        }

        Column {
            visible: root.running
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
            spacing: 14
            Row {
                width: parent.width
                spacing: 18
                Gauge {
                    width: 104; height: 104
                    thickness: 7
                    value: Rating.progress
                    Heading { anchors.centerIn: parent; text: Math.round(Rating.progress * 100) + "%"; font.pixelSize: 24 }
                }
                Label { width: parent.width - 122; anchors.verticalCenter: parent.verticalCenter; text: Rating.stageText; strong: true; font.pixelSize: 15; wrapMode: Text.WordWrap; maximumLineCount: 4 }
            }
            Column {
                width: parent.width
                spacing: 6
                Repeater {
                    model: root.running ? Rating.found : []
                    Item {
                        id: line
                        required property int index
                        required property var modelData
                        width: side.width
                        height: 28
                        opacity: 0
                        Component.onCompleted: appear.start()
                        SequentialAnimation { id: appear; PauseAnimation { duration: line.index * 140 } NumberAnimation { target: line; property: "opacity"; to: 1; duration: 260 } }
                        Icon { id: sign; anchors { left: parent.left; verticalCenter: parent.verticalCenter } name: line.modelData.icon; size: 17; color: Theme.accent }
                        Label { anchors { left: sign.right; leftMargin: 11; right: parent.right; verticalCenter: parent.verticalCenter } text: line.modelData.name; font.pixelSize: 13 }
                    }
                }
            }
            NeonButton { anchors.left: parent.left; kind: "quiet"; icon: "x"; text: Tr.s.cancel; onClicked: Rating.cancel() }
        }
    }
}
