import QtQuick

Item {
    id: root
    property string icon: ""
    property string tip: ""
    property bool danger: false
    property bool lit: false
    property bool spin: false
    signal clicked()
    width: 38; height: 34
    Accessible.role: Accessible.Button
    Accessible.name: tip
    Rectangle {
        anchors.fill: parent
        radius: 9
        color: area.containsMouse ? Theme.alpha(root.danger ? Theme.mute : Theme.accent, 0.14) : "transparent"
        Behavior on color { ColorAnimation { duration: 120 } }
    }
    Icon {
        id: glyph
        anchors.centerIn: parent
        name: root.icon
        size: 17
        weight: root.lit ? 2.4 : 1.75
        color: root.lit ? Theme.warn : (area.containsMouse ? Theme.text : Theme.dim)
        RotationAnimation on rotation { running: root.spin && root.visible; onStopped: glyph.rotation = 0; loops: Animation.Infinite; from: 0; to: 360; duration: 1100 }
    }
    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.clicked() }
    Tip { text: root.tip; shown: area.containsMouse; below: true }
}
