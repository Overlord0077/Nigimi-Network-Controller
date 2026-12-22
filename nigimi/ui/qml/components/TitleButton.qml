import QtQuick

Item {
    id: root
    property string icon: ""
    property string tip: ""
    property bool danger: false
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
    Icon { anchors.centerIn: parent; name: root.icon; size: 17; color: area.containsMouse ? Theme.text : Theme.dim }
    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.clicked() }
    Tip { text: root.tip; shown: area.containsMouse; below: true }
}
