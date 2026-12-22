import QtQuick

// Заголовок страницы, вкладки рядом с ним и кнопки справа.
Item {
    id: root
    property string title: ""
    property string text: ""
    property var tabs: []
    property var tab
    signal picked(string key)
    default property alias actions: row.data
    width: parent ? parent.width : 0
    height: 60

    Column {
        anchors { left: parent.left; right: row.left; rightMargin: 24; verticalCenter: parent.verticalCenter }
        spacing: root.tabs.length > 0 ? 2 : 4
        Row {
            width: parent.width
            spacing: 18
            Heading {
                width: root.tabs.length > 0 ? implicitWidth : parent.width
                text: root.title
                font.pixelSize: 25
                font.weight: Font.Bold
                elide: Text.ElideRight
            }
            Segmented {
                visible: root.tabs.length > 0
                anchors.verticalCenter: parent.verticalCenter
                options: root.tabs
                value: root.tab
                onPicked: (key) => root.picked(key)
            }
        }
        Label { width: parent.width; text: root.text; color: Theme.dim; font.pixelSize: 13 }
    }
    Row {
        id: row
        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
        spacing: 12
    }
}
