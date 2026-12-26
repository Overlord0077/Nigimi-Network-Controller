import QtQuick

// Мини-панель строкой или столбиком.
Item {
    id: root
    property bool column: false
    property real zoom: 1
    property real back: 0.6
    property bool hot: false  // мышь над панелью: её можно взять
    property alias cam: cam
    readonly property color lamp: Game.active ? Theme.ok : Theme.accent
    implicitWidth: flow.implicitWidth + 24 * zoom
    implicitHeight: flow.implicitHeight + (column ? 16 : 10) * zoom

    MiniData { id: numbers }
    NeonRect {
        anchors.fill: parent
        radius: 9 * root.zoom
        spread: 2
        pad: 4
        stroke: 1.2
        glow: root.hot ? 0.8 : 0.25 * root.back
        lineAlpha: root.hot ? 1 : Math.min(0.75, root.back * 1.3)
        colorA: root.lamp
        colorB: Theme.accent2
        fillA: Theme.alpha(Theme.bg, root.back)
    }
    Rectangle {
        anchors { left: parent.left; verticalCenter: parent.verticalCenter; leftMargin: 5 * root.zoom }
        width: 3 * root.zoom
        height: parent.height - 14 * root.zoom
        radius: width / 2
        color: root.lamp
    }
    Grid {
        id: flow
        anchors { left: parent.left; leftMargin: 14 * root.zoom; verticalCenter: parent.verticalCenter }
        columns: root.column ? 1 : 99
        columnSpacing: 14 * root.zoom
        rowSpacing: 4 * root.zoom
        verticalItemAlignment: Grid.AlignVCenter
        Repeater {
            model: Settings.stripItems
            MiniCell { required property string modelData; key: modelData; data_: numbers; zoom: root.zoom }
        }
        MiniCam { id: cam; zoom: root.zoom }
    }
}
