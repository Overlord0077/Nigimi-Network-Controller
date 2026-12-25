import QtQuick

// Карточка темы: маленькое окно, где всё в её цветах: фон, карточка, линии, буквы и три главных цвета.
Item {
    id: root
    property string key: "arcane"
    property string title: ""
    property bool selected: false
    readonly property var p: Palettes[key]
    signal clicked()
    height: 104
    activeFocusOnTab: true
    Accessible.role: Accessible.RadioButton
    Accessible.name: title
    Accessible.checked: selected
    Keys.onSpacePressed: root.clicked()
    Keys.onReturnPressed: root.clicked()
    scale: area.pressed ? 0.98 : 1
    Behavior on scale { NumberAnimation { duration: 110 } }

    NeonRect {
        anchors.fill: parent
        radius: 14
        spread: 11
        stroke: root.selected || root.activeFocus ? 1.8 : 1.1
        colorA: root.selected || area.containsMouse ? root.p.a : root.p.lineHi
        colorB: root.selected || area.containsMouse ? root.p.b : root.p.line
        fillA: root.p.bg
        fillB: root.p.far
        glow: root.selected ? 0.6 : (area.containsMouse ? 0.3 : 0)
        inner: root.selected ? 0.12 : 0
        sweep: root.selected ? 1 : 0
        Behavior on glow { NumberAnimation { duration: 200 } }
    }
    Rectangle {
        id: plate
        anchors { left: parent.left; right: parent.right; top: parent.top; bottom: label.top; margins: 9; bottomMargin: 7 }
        radius: 9
        color: root.p.surfaceSolid
        border.width: 1
        border.color: root.p.line
        Gauge {
            id: ring
            anchors { left: parent.left; leftMargin: 1; verticalCenter: parent.verticalCenter }
            height: parent.height + 6; width: height
            value: 0.72; thickness: 4.5; glow: 0.6
            colorA: root.p.a; colorB: Theme.light(Qt.color(root.p.a), 0.45); track: root.p.line
        }
        Column {
            anchors { left: ring.right; leftMargin: 5; right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
            spacing: 6
            Rectangle { width: parent.width * 0.86; height: 5; radius: 3; color: root.p.text }
            Rectangle { width: parent.width * 0.60; height: 4; radius: 2; color: root.p.faint }
            Row {
                id: dots
                spacing: Math.min(5, parent.width * 0.1)
                Repeater {
                    model: [root.p.a, root.p.b, root.p.c]
                    Rectangle { required property string modelData; width: Math.min(13, (dots.parent.width - dots.spacing * 2) / 3); height: Math.min(6, width); radius: 3; color: modelData }
                }
            }
        }
    }
    Label { id: label; anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 12; rightMargin: 10; bottomMargin: 9 } text: root.title; font.pixelSize: 13; font.weight: root.selected ? Font.DemiBold : Font.Medium; color: root.selected ? root.p.text : root.p.dim }
    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.clicked() }
}
