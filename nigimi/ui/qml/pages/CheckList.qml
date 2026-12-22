import QtQuick
import "../components"

// Находки проверки: сначала то, что мешает сильнее.
Item {
    id: page
    readonly property bool running: Check.state === "running"
    readonly property bool done: Check.state === "done"
    readonly property color tone: Check.problems > 0 ? Theme.warn : Theme.ok

    // --- до первой проверки -------------------------------------------------------------------
    Column {
        visible: !page.done
        anchors.centerIn: parent
        width: 460
        spacing: 18
        Gauge {
            anchors.horizontalCenter: parent.horizontalCenter
            width: 190; height: 190
            thickness: 9
            value: page.running ? Check.progress : 0
            Icon { anchors.centerIn: parent; name: "stethoscope"; size: 62; weight: 1.6; color: Theme.accent; visible: !page.running }
            Heading { anchors.centerIn: parent; visible: page.running; text: Math.round(Check.progress * 100) + "%"; font.pixelSize: 36 }
        }
        Heading { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: page.running ? Tr.s.chk_running : Tr.s.chk_start_title; font.pixelSize: 21 }
        Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: Tr.s.chk_start_text; color: Theme.dim; font.pixelSize: 13; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.25 }
        NeonButton { anchors.horizontalCenter: parent.horizontalCenter; visible: !page.running; kind: "solid"; icon: "scan-search"; text: Tr.s.chk_start; onClicked: Check.run() }
    }

    // --- итог ----------------------------------------------------------------------------------
    Card {
        id: sum
        visible: page.done
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 84
        active: true
        tone: page.tone
        tone2: page.tone
        IconBox { id: badge; anchors { left: parent.left; verticalCenter: parent.verticalCenter } icon: Check.problems > 0 ? "triangle-alert" : "circle-check"; size: 46; tone: page.tone }
        Column {
            anchors { left: badge.right; leftMargin: 16; right: counts.left; rightMargin: 16; verticalCenter: parent.verticalCenter }
            spacing: 3
            Heading { width: parent.width; text: Check.problems > 0 ? Tr.f("chk_bad", { n: Check.problems }) : Tr.s.chk_fine; font.pixelSize: 19; elide: Text.ElideRight }
            Label { width: parent.width; text: Check.problems > 0 ? Tr.s.chk_bad_text : (Check.tips > 0 ? Tr.s.chk_fine_tips : Tr.s.chk_fine_text); color: Theme.dim; font.pixelSize: 13 }
        }
        Row {
            id: counts
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            spacing: 8
            Chip { icon: "triangle-alert"; tone: Theme.warn; text: Check.problems }
            Chip { icon: "info"; tone: Theme.accent; text: Check.tips }
            Chip { icon: "check"; tone: Theme.ok; text: Check.good }
        }
    }
    ListView {
        id: list
        visible: page.done
        anchors { left: parent.left; right: parent.right; top: sum.bottom; topMargin: 8; bottom: parent.bottom; leftMargin: -12; rightMargin: -14 }
        leftMargin: 12; rightMargin: 14; topMargin: 6; bottomMargin: 10
        clip: true
        spacing: 8
        model: Check.rows
        boundsBehavior: Flickable.StopAtBounds
        delegate: Card {
            id: row
            required property string level
            required property string icon_
            required property string title
            required property string text
            required property string action
            required property string button
            readonly property bool good: level === "good"
            readonly property color tint: ({ bad: Theme.mute, warn: Theme.warn, tip: Theme.accent, good: Theme.ok })[level]
            width: ListView.view.width - 26
            height: good ? 50 : Math.max(68, words.implicitHeight + 26)
            padding: 0
            radius: 14
            IconBox { id: pic; anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter } icon: row.icon_; tone: row.tint; size: row.good ? 30 : 38 }
            Column {
                id: words
                anchors { left: pic.right; leftMargin: 14; right: go.visible ? go.left : parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter }
                spacing: 3
                Label { width: parent.width; text: row.title; font.weight: row.good ? Font.Medium : Font.DemiBold; font.pixelSize: row.good ? 13 : 14; color: row.good ? Theme.dim : Theme.text; wrapMode: Text.WordWrap; maximumLineCount: 2 }
                Label { width: parent.width; visible: !row.good && row.text !== ""; text: row.text; color: Theme.dim; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.15 }
            }
            NeonButton { id: go; visible: row.button !== ""; anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter } compact: true; tone: row.tint === Theme.accent ? Theme.accent : row.tint; text: row.button; onClicked: Check.act(row.action) }
        }
    }
}
