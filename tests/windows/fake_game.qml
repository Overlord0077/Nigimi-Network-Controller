import QtQuick

// Подставная игра с такой же раскладкой, как в GTA 5 RP: чат слева сверху, карта слева снизу, деньги справа снизу.
Rectangle {
    id: scene
    gradient: Gradient {
        GradientStop { position: 0; color: "#7fa6c4" }
        GradientStop { position: 0.5; color: "#d9c39a" }
        GradientStop { position: 0.51; color: "#5d6b4c" }
        GradientStop { position: 1; color: "#2c3226" }
    }
    Repeater {
        model: 14
        Rectangle {
            required property int index
            width: 90; height: 90 + index % 5 * 60
            x: index * scene.width / 14
            y: scene.height * 0.5 - height
            color: Qt.hsla(0.08, 0.12, 0.35 + index % 4 * 0.1, 1)
        }
    }
    Rectangle {
        anchors.centerIn: parent
        width: 140; height: 140; radius: 20
        color: "#30343c"
        NumberAnimation on rotation { from: 0; to: 360; duration: 3000; loops: Animation.Infinite }
    }
    Column {
        x: 36; y: 60; spacing: 6
        Repeater { model: 7; Text { required property int index; text: "[чат] сообщение номер " + (index + 1) + ", которое нельзя закрывать"; color: "white"; font.pixelSize: 15; style: Text.Outline } }
    }
    Text { anchors { right: parent.right; top: parent.top; margins: 16 } text: "СЕРВЕР, ID 1"; color: "white"; font.pixelSize: 17; style: Text.Outline }
    Rectangle { x: 20; anchors { bottom: parent.bottom; bottomMargin: 30 } width: 300; height: 180; color: "#80203820"; border.color: "white" }
    Text { anchors { right: parent.right; bottom: parent.bottom; margins: 24 } text: "1 000 $"; color: "#9dff9d"; font.pixelSize: 24; style: Text.Outline }
}
