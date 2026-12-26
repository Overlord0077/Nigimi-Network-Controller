import QtQuick

// Пункт меню. Активный светится и держит неоновую риску слева.
FocusScope {
    id: root
    property string icon: ""
    property string text: ""
    property bool current: false
    property int badge: 0
    property bool lamp: false  // зелёный огонёк: идёт съёмка
    signal clicked()
    height: 44
    activeFocusOnTab: true
    Accessible.role: Accessible.PageTab
    Accessible.name: text
    Accessible.onPressAction: root.clicked()
    Keys.onReturnPressed: root.clicked()
    Keys.onSpacePressed: root.clicked()

    property real on: current ? 1 : 0
    Behavior on on { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
    readonly property bool hot: area.containsMouse || activeFocus

    NeonRect {
        anchors.fill: parent
        radius: 12
        spread: 10
        stroke: 1.2
        lineAlpha: Math.max(root.on, root.hot ? 0.45 : 0)
        fillA: Theme.alpha(Theme.accent, 0.13 * root.on + (root.hot ? 0.05 : 0))
        fillB: Theme.alpha(Theme.accent2, 0.13 * root.on + (root.hot ? 0.04 : 0))
        glow: 0.36 * root.on
        inner: 0.16 * root.on
    }
    Rectangle {
        anchors { left: parent.left; leftMargin: 1; verticalCenter: parent.verticalCenter }
        width: 3
        height: 20 * root.on
        radius: 2
        color: Theme.accent
        opacity: root.on
    }
    Icon {
        id: glyph
        anchors { left: parent.left; leftMargin: 16; verticalCenter: parent.verticalCenter }
        name: root.icon
        size: 19
        weight: root.current ? 2.1 : 1.75
        color: root.current ? Theme.accent : (root.hot ? Theme.text : Theme.dim)
    }
    Label {
        anchors { left: glyph.right; leftMargin: 13; right: count.left; rightMargin: 6; verticalCenter: parent.verticalCenter }
        text: root.text
        font.pixelSize: 14
        font.weight: root.current ? Font.DemiBold : Font.Medium
        color: root.current ? Theme.text : (root.hot ? Theme.text : Theme.dim)
    }
    Rectangle {
        id: count
        anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
        visible: root.badge > 0
        width: visible ? Math.max(20, number.implicitWidth + 12) : 0
        height: 20
        radius: 10
        color: Theme.alpha(Theme.spark, 0.18)
        Label { id: number; anchors.centerIn: parent; text: root.badge; font.pixelSize: 11; strong: true; color: Theme.spark }
    }
    Rectangle { visible: root.lamp; anchors { right: parent.right; rightMargin: 17; verticalCenter: parent.verticalCenter } width: 9; height: 9; radius: 5; color: Theme.ok }
    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.clicked() }
}
