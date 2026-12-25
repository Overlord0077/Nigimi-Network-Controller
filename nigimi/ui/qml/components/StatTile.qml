import QtQuick

// Плитка с кольцом и историей за минуту: загрузка железа или пинг.
Card {
    id: root
    property string icon: ""
    property string title: ""
    property string value: ""
    property string unit: ""
    property string detail: ""
    property string extra: ""
    property color extraTone: Theme.dim
    property real level: 0
    property var history: []
    property real ceiling: 100
    property color toneA: Theme.accent
    property color toneB: Theme.light(toneA, 0.45)
    padding: 0
    hoverable: true
    wash: 0.42
    tone: toneA
    tone2: toneB

    Item {
        id: ring
        anchors { left: parent.left; leftMargin: 14; top: parent.top; topMargin: 14 }
        width: 86; height: 86
        Gauge { anchors.fill: parent; anchors.margins: -8; value: root.level; colorA: root.toneA; colorB: root.toneB; thickness: 6 }
        Icon { anchors.centerIn: parent; name: root.icon; size: 24; color: root.toneA }
    }
    Column {
        anchors { left: ring.right; leftMargin: 14; right: parent.right; rightMargin: 12; verticalCenter: ring.verticalCenter }
        spacing: -1
        Label { width: parent.width; text: root.title; color: Theme.dim; font.pixelSize: 13; font.weight: Font.Medium }
        Row {
            width: parent.width
            spacing: 4
            Heading { id: big; text: root.value; font.pixelSize: 34; font.weight: Font.Bold; height: 42 }
            Label { anchors.baseline: big.baseline; text: root.unit; font.pixelSize: 14; color: Theme.dim; strong: true }
            Label { anchors.baseline: big.baseline; leftPadding: 6; text: root.extra; font.pixelSize: 13; color: root.extraTone; strong: true; visible: text !== "" }
        }
    }
    Label {
        anchors { left: parent.left; right: parent.right; leftMargin: 18; rightMargin: 18; top: ring.bottom; topMargin: 4 }
        text: root.detail
        font.pixelSize: 12
        color: Theme.dim
    }
    NeonChart {
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 1 }
        height: Math.max(0, root.height - 136)
        visible: height > 26
        grid: false
        minTop: root.ceiling / 1.12
        lineWidth: 1.5
        colorA: root.toneA
        valuesA: root.history
        opacity: 0.85
    }
}
