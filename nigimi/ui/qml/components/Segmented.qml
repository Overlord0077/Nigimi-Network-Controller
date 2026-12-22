import QtQuick

// Выбор одного из нескольких. options: [{ key, text, icon, tip, tone }]
Rectangle {
    id: root
    property var options: []
    property var value
    property real cell: 0
    signal picked(var key)
    height: 32
    width: row.width + 6
    radius: 10
    color: Theme.well
    border.width: 1
    border.color: Theme.line

    Row {
        id: row
        x: 3
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2
        Repeater {
            model: root.options
            Item {
                id: item
                required property var modelData
                readonly property bool chosen: root.value === modelData.key
                readonly property color tone: modelData.tone || Theme.accent
                width: root.cell > 0 ? root.cell : content.width + 20
                height: 26
                activeFocusOnTab: true
                Accessible.role: Accessible.RadioButton
                Accessible.name: modelData.text || modelData.tip || ""
                Accessible.checked: chosen
                Keys.onSpacePressed: root.picked(modelData.key)
                Keys.onReturnPressed: root.picked(modelData.key)
                NeonRect {
                    anchors.fill: parent
                    radius: 8
                    spread: 6
                    stroke: item.activeFocus ? 2 : 1.2
                    colorA: item.tone
                    colorB: item.tone
                    lineAlpha: item.chosen ? 1 : (item.activeFocus ? 0.7 : 0)
                    fillA: Theme.alpha(item.tone, item.chosen ? 0.22 : (area.containsMouse ? 0.10 : 0))
                    glow: item.chosen ? 0.35 : 0
                }
                Row {
                    id: content
                    anchors.centerIn: parent
                    spacing: 6
                    Icon {
                        visible: !!item.modelData.icon
                        anchors.verticalCenter: parent.verticalCenter
                        name: item.modelData.icon || ""
                        size: 15
                        weight: 2
                        color: item.chosen ? item.tone : Theme.dim
                    }
                    Label {
                        visible: !!item.modelData.text
                        anchors.verticalCenter: parent.verticalCenter
                        text: item.modelData.text || ""
                        font.pixelSize: 12
                        font.weight: Font.Medium
                        color: item.chosen ? Theme.text : Theme.dim
                    }
                }
                MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.picked(item.modelData.key) }
                Tip { text: item.modelData.tip || ""; shown: area.containsMouse }
            }
        }
    }
}
