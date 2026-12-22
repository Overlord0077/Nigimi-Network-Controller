import QtQuick

// Карточка темы: маленькое окно в её цветах.
Item {
    id: root
    property string key: "arcane"
    property string title: ""
    property bool selected: false
    readonly property var p: Theme.palettes[key]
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
        colorA: root.p.a
        colorB: root.p.b
        lineAlpha: root.selected ? 1 : (area.containsMouse ? 0.9 : 0.4)
        fillA: root.p.bg
        fillB: root.p.bg
        glow: root.selected ? 0.6 : (area.containsMouse ? 0.3 : 0)
        inner: root.selected ? 0.18 : 0.06
        sweep: root.selected ? 1 : 0
        Behavior on glow { NumberAnimation { duration: 200 } }
    }
    Item {
        anchors { left: parent.left; right: parent.right; top: parent.top; bottom: label.top; margins: 12; bottomMargin: 6 }
        Gauge { id: ring; height: parent.height; width: height; value: 0.72; thickness: 5; colorA: root.p.a; colorB: root.p.b; glow: 0.7 }
        Column {
            anchors { left: ring.right; leftMargin: 12; right: parent.right; verticalCenter: parent.verticalCenter }
            spacing: 6
            Rectangle { width: parent.width * 0.9; height: 6; radius: 3; gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: root.p.a } GradientStop { position: 1; color: root.p.b } } }
            Rectangle { width: parent.width * 0.62; height: 5; radius: 3; color: "#3a4768" }
            Rectangle { width: parent.width * 0.42; height: 5; radius: 3; color: "#26304a" }
        }
    }
    Label { id: label; anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 12; rightMargin: 10; bottomMargin: 10 } text: root.title; font.pixelSize: 13; font.weight: root.selected ? Font.DemiBold : Font.Medium; color: root.selected ? "#ffffff" : Theme.dim }
    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.clicked() }
}
