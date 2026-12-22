import QtQuick

// Маленький монитор с шестью местами: щёлкнул, и полоска переехала туда.
Item {
    id: root
    property string value: "t"
    property bool taskbar: true
    signal picked(string spot)
    implicitWidth: 172
    implicitHeight: 104
    readonly property var spots: ["tl", "t", "tr", "bl", "b", "br"]

    Rectangle {
        id: glass
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: parent.height - 12
        radius: 9
        color: Theme.well
        border.width: 1.5
        border.color: Theme.lineHi
        Rectangle {
            anchors { fill: parent; margins: 5 }
            radius: 5
            gradient: Gradient {
                GradientStop { position: 0; color: Theme.alpha(Theme.accent2, 0.30) }
                GradientStop { position: 0.62; color: Theme.alpha(Theme.accent, 0.12) }
                GradientStop { position: 1; color: Theme.alpha(Theme.accent, 0.03) }
            }
        }
        Repeater {
            model: root.spots
            Item {
                id: spot
                required property string modelData
                readonly property bool chosen: root.value === modelData
                width: (glass.width - 10) / 3
                height: (glass.height - 10) / 2
                x: 5 + (modelData.indexOf("l") >= 0 ? 0 : (modelData.indexOf("r") >= 0 ? 2 : 1)) * width
                y: 5 + (modelData[0] === "b" ? height : 0)
                activeFocusOnTab: true
                Accessible.role: Accessible.RadioButton
                Accessible.name: Tr.s["spot_" + modelData]
                Accessible.checked: chosen
                Keys.onSpacePressed: root.picked(modelData)
                Keys.onReturnPressed: root.picked(modelData)
                NeonRect {
                    width: 34; height: 9; radius: 4
                    x: spot.modelData.indexOf("l") >= 0 ? 5 : (spot.modelData.indexOf("r") >= 0 ? parent.width - width - 5 : (parent.width - width) / 2)
                    y: spot.modelData[0] === "b" ? parent.height - height - 5 : 5
                    spread: 7
                    stroke: spot.activeFocus ? 2 : 1.2
                    colorA: spot.chosen ? Theme.accent : Theme.lineHi
                    colorB: spot.chosen ? Theme.accent2 : Theme.lineHi
                    fillA: spot.chosen ? Theme.accent : Theme.alpha(Theme.accent, area.containsMouse ? 0.35 : 0.06)
                    fillB: spot.chosen ? Theme.accent2 : fillA
                    lineAlpha: spot.chosen || area.containsMouse ? 1 : 0.7
                    glow: spot.chosen ? 0.9 : (area.containsMouse ? 0.4 : 0)
                }
                MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.picked(spot.modelData) }
                Tip { text: Tr.s["spot_" + spot.modelData]; shown: area.containsMouse }
            }
        }
    }
    Rectangle { anchors { horizontalCenter: parent.horizontalCenter; top: glass.bottom } width: 16; height: 6; color: Theme.lineHi }
    Rectangle { anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom } width: 54; height: 5; radius: 2.5; color: Theme.lineHi }
}
