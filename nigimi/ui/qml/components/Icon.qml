import QtQuick
import QtQuick.Window

Image {
    id: root
    property string name: "circle"
    property color color: Theme.text
    property real size: 18
    property real weight: 1.75
    width: size
    height: size
    sourceSize: Qt.size(Math.ceil(size * Screen.devicePixelRatio), Math.ceil(size * Screen.devicePixelRatio))
    source: name === "" ? "" : "image://ic/" + name + "/" + String(color).replace("#", "") + "/" + weight
    fillMode: Image.PreserveAspectFit
    smooth: true
    antialiasing: true
}
