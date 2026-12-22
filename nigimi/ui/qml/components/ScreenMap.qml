import QtQuick

// Экран в уменьшенном виде: видно, где лежит мини-панель и сколько она занимает. Щёлкнул место, и она переехала.
Item {
    id: root
    property string value: "t"  // пусто, если панель поставили мышью
    property rect mark
    signal picked(string spot)
    readonly property var spots: ["tl", "t", "tr", "bl", "b", "br"]
    readonly property real wide: Math.min(width, (height - 14) * 16 / 9)

    Rectangle {
        id: glass
        anchors { horizontalCenter: parent.horizontalCenter; top: parent.top }
        width: root.wide
        height: width * 9 / 16
        radius: 10
        color: Theme.well
        border.width: 1.5
        border.color: Theme.lineHi
        Item {
            id: view
            anchors { fill: parent; margins: 5 }
            Rectangle {
                anchors.fill: parent
                radius: 6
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
                    width: view.width / 3
                    height: view.height / 2
                    x: (modelData.indexOf("l") >= 0 ? 0 : (modelData.indexOf("r") >= 0 ? 2 : 1)) * width
                    y: modelData[0] === "b" ? height : 0
                    activeFocusOnTab: true
                    Accessible.role: Accessible.RadioButton
                    Accessible.name: Tr.s["spot_" + modelData]
                    Accessible.checked: chosen
                    Keys.onSpacePressed: root.picked(modelData)
                    Keys.onReturnPressed: root.picked(modelData)
                    Rectangle {
                        width: 46; height: 11; radius: 5
                        x: spot.modelData.indexOf("l") >= 0 ? 7 : (spot.modelData.indexOf("r") >= 0 ? parent.width - width - 7 : (parent.width - width) / 2)
                        y: spot.modelData[0] === "b" ? parent.height - height - 7 : 7
                        opacity: spot.chosen ? 0 : 1
                        color: Theme.alpha(Theme.accent, area.containsMouse ? 0.30 : 0.05)
                        border.width: spot.activeFocus ? 2 : 1
                        border.color: area.containsMouse || spot.activeFocus ? Theme.accent : Theme.lineHi
                    }
                    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.picked(spot.modelData) }
                    Tip { text: Tr.s["spot_" + spot.modelData]; shown: area.containsMouse }
                }
            }
            NeonRect {
                readonly property real thick: Math.max(9, root.mark.height * view.height)
                visible: root.mark.width > 0
                width: Math.max(24, root.mark.width * view.width)
                height: thick
                radius: Math.min(6, height / 2)
                x: Math.max(2, Math.min(view.width - width - 2, (root.mark.x + root.mark.width / 2) * view.width - width / 2))
                y: Math.max(2, Math.min(view.height - height - 2, (root.mark.y + root.mark.height / 2) * view.height - height / 2))
                spread: 7
                colorA: Theme.accent
                colorB: Theme.accent2
                fillA: Theme.accent
                fillB: Theme.accent2
                glow: 0.9
                Behavior on x { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
                Behavior on y { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
            }
        }
    }
    Rectangle { anchors { horizontalCenter: parent.horizontalCenter; top: glass.bottom } width: 20; height: 8; color: Theme.lineHi }
    Rectangle { anchors { horizontalCenter: parent.horizontalCenter; top: glass.bottom; topMargin: 8 } width: 70; height: 5; radius: 2.5; color: Theme.lineHi }
}
