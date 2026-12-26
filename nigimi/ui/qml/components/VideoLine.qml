import QtQuick

// Строка без значка: слева что настраиваем, справа чем.
Item {
    id: root
    property string title: ""
    default property alias control: slot.data
    width: parent ? parent.width : 0
    height: Math.max(32, slot.implicitHeight)
    Label { anchors { left: parent.left; right: slot.left; rightMargin: 10; verticalCenter: parent.verticalCenter } text: root.title; font.pixelSize: 13 }
    Row { id: slot; anchors { right: parent.right; verticalCenter: parent.verticalCenter } }
}
