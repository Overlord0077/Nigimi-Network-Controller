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
    // у кнопки выбора может быть свой цвет, тогда он виден и до щелчка
    readonly property bool own: selectable && tone !== Theme.dim
    readonly property color lead: own ? tone : Theme.accent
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
        colorA: root.selected ? root.lead : Theme.mix(Theme.lineHi, root.lead, root.own ? 0.30 : 0)
        colorB: root.selected ? (root.own ? root.lead : Theme.accent2) : Theme.lineHi
        lineAlpha: root.selected ? 1 : (area.containsMouse ? 1 : 0.7)
        fillA: Theme.alpha(root.lead, root.selected ? 0.20 : (area.containsMouse ? 0.10 : 0))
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
            color: root.selectable ? (root.selected ? Theme.text : (root.own ? Theme.mix(Theme.dim, root.tone, 0.75) : root.tone)) : Theme.mix(root.tone, Qt.color("#ffffff"), 0.18)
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
