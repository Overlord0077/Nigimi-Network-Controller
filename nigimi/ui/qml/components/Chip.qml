import QtQuick

// Маленькая метка: цветная точка или иконка и короткий текст.
Item {
    id: root
    property string text: ""
    property string icon: ""
    property color tone: Theme.dim
    property bool filled: true
    property bool selectable: false
    property bool selected: false
    signal clicked()

    implicitHeight: selectable ? 32 : 24
    implicitWidth: row.implicitWidth + (selectable ? 26 : 18)
    activeFocusOnTab: selectable
    Accessible.role: selectable ? Accessible.RadioButton : Accessible.StaticText
    Accessible.name: text
    Accessible.checked: selected
    Keys.onSpacePressed: if (selectable) root.clicked()
    Keys.onReturnPressed: if (selectable) root.clicked()

    NeonRect {
        visible: root.selectable
        anchors.fill: parent
        radius: height / 2
        spread: 7
        stroke: root.activeFocus ? 2 : 1.2
        colorA: root.selected ? Theme.accent : Theme.lineHi
        colorB: root.selected ? Theme.accent2 : Theme.lineHi
        lineAlpha: root.selected ? 1 : (area.containsMouse ? 1 : 0.7)
        fillA: root.selected ? Theme.alpha(Theme.accent, 0.20) : Theme.alpha(Theme.accent, area.containsMouse ? 0.08 : 0.0)
        glow: root.selected ? 0.42 : 0
        inner: root.selected ? 0.18 : 0
    }
    Rectangle {
        visible: !root.selectable && root.filled
        anchors.fill: parent
        radius: height / 2
        color: Theme.alpha(root.tone, 0.13)
        border.width: 1
        border.color: Theme.alpha(root.tone, 0.38)
    }
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 6
        Icon {
            visible: root.icon !== ""
            anchors.verticalCenter: parent.verticalCenter
            name: root.icon
            size: root.selectable ? 15 : 13
            weight: 2
            color: label.color
        }
        Label {
            id: label
            anchors.verticalCenter: parent.verticalCenter
            text: root.text
            font.pixelSize: root.selectable ? 13 : 12
            font.weight: Font.Medium
            color: root.selectable ? (root.selected ? Theme.text : Theme.dim) : Theme.mix(root.tone, Qt.color("#ffffff"), 0.18)
        }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        enabled: root.selectable
        hoverEnabled: root.selectable
        cursorShape: root.selectable ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: root.clicked()
    }
}
