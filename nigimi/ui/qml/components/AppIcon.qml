import QtQuick

// Значок программы по пути к её exe.
Image {
    property string path: ""
    property real size: 28
    width: size
    height: size
    sourceSize: Qt.size(size * 2, size * 2)
    source: "image://exe/" + encodeURIComponent(path)
    smooth: true
    mipmap: true
    asynchronous: true
}
