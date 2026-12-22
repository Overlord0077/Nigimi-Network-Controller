import QtQuick

// Заголовок страницы и кнопки справа.
Item {
    id: root
    property string title: ""
    property string text: ""
    default property alias actions: row.data
    width: parent ? parent.width : 0
    height: 60

    Column {
        anchors { left: parent.left; right: row.left; rightMargin: 24; verticalCenter: parent.verticalCenter }
        spacing: 4
        Heading { width: parent.width; text: root.title; font.pixelSize: 25; font.weight: Font.Bold; elide: Text.ElideRight }
        Label { width: parent.width; text: root.text; color: Theme.dim; font.pixelSize: 13 }
    }
    Row {
        id: row
        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
        spacing: 12
    }
}
