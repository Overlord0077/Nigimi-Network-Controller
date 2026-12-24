import QtQuick

// Карточка живого фона: он сам, только маленький.
Item {
    id: root
    property string key: "aurora"
    property string title: ""
    property bool selected: false
    signal clicked()
    height: 118
    activeFocusOnTab: true
    Accessible.role: Accessible.RadioButton
    Accessible.name: title
    Accessible.checked: selected
    Keys.onSpacePressed: root.clicked()
    Keys.onReturnPressed: root.clicked()
    scale: area.pressed ? 0.98 : 1
    Behavior on scale { NumberAnimation { duration: 110 } }

    Backdrop { anchors { fill: parent; margins: 1 } name: root.key; zoom: 2.4; corner: 13 * zoom; power: 1 }
    Rectangle {  // под названием темнее, чтобы оно читалось на любом фоне
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 1 }
        height: 46
        bottomLeftRadius: 13
        bottomRightRadius: 13
        gradient: Gradient { GradientStop { position: 0; color: "transparent" } GradientStop { position: 0.62; color: Theme.alpha(Theme.bg, 0.88) } }
    }
    NeonRect {
        anchors.fill: parent
        radius: 14
        spread: 11
        stroke: root.selected || root.activeFocus ? 1.8 : 1.1
        lineAlpha: root.selected ? 1 : (area.containsMouse ? 0.9 : 0.4)
        fillA: "transparent"
        glow: root.selected ? 0.55 : (area.containsMouse ? 0.3 : 0)
        sweep: root.selected ? 1 : 0
        Behavior on glow { NumberAnimation { duration: 200 } }
    }
    Label { anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 13; rightMargin: 10; bottomMargin: 8 } text: root.title; font.pixelSize: 13; font.weight: root.selected ? Font.DemiBold : Font.Normal; color: root.selected ? Theme.text : Theme.dim }
    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.clicked() }
}
