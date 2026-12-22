import QtQuick

// Пустой список: что здесь появится.
Column {
    id: root
    property string icon: "circle"
    property string title: ""
    property string text: ""
    property bool spin: false
    width: Math.min(parent ? parent.width - 40 : 320, 380)
    spacing: 10
    Icon {
        id: glyph
        anchors.horizontalCenter: parent.horizontalCenter
        name: root.icon
        size: 34
        color: Theme.faint
        RotationAnimation on rotation { running: root.spin && root.visible && Theme.motion; loops: Animation.Infinite; from: 0; to: 360; duration: 1400 }
    }
    Label { width: parent.width; visible: root.title !== ""; horizontalAlignment: Text.AlignHCenter; text: root.title; strong: true; font.pixelSize: 15; wrapMode: Text.WordWrap }
    Label { width: parent.width; visible: root.text !== ""; horizontalAlignment: Text.AlignHCenter; text: root.text; color: Theme.dim; font.pixelSize: 13; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.2 }
}
