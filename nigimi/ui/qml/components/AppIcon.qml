import QtQuick

// Значок программы по пути к её exe. letter: чья первая буква нужна, если значка нет.
Image {
    property string path: ""
    property string letter: ""
    property real size: 28
    width: size
    height: size
    sourceSize: Qt.size(size * 2, size * 2)
    source: "image://exe/" + encodeURIComponent(path) + (letter !== "" ? "|" + encodeURIComponent(letter) : "")
    smooth: true
    mipmap: true
    asynchronous: true
}
