import QtQuick
import QtQuick.Shapes

// Вентилятор: кольцо и семь лопастей. Крутится, пока в окне идёт время.
Item {
    id: root
    property color tone: Theme.accent
    property real pace: 60  // градусов в секунду
    Rectangle { anchors.fill: parent; radius: width / 2; color: Theme.alpha(root.tone, 0.06); border.width: 1; border.color: Theme.alpha(root.tone, 0.55) }
    Item {
        anchors.fill: parent
        anchors.margins: root.width * 0.09
        rotation: (Clock.time * root.pace) % 360
        Repeater {
            model: 7
            Shape {
                required property int index
                anchors.fill: parent
                rotation: index * 360 / 7
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    strokeColor: "transparent"
                    fillColor: Theme.alpha(root.tone, 0.34)
                    startX: root.width * 0.41; startY: root.width * 0.33
                    PathQuad { x: root.width * 0.60; y: root.width * 0.02; controlX: root.width * 0.40; controlY: root.width * 0.10 }
                    PathQuad { x: root.width * 0.50; y: root.width * 0.36; controlX: root.width * 0.62; controlY: root.width * 0.20 }
                }
            }
        }
    }
    Rectangle { anchors.centerIn: parent; width: parent.width * 0.26; height: width; radius: width / 2; color: Theme.surfaceSolid; border.width: 1; border.color: Theme.alpha(root.tone, 0.7) }
}
