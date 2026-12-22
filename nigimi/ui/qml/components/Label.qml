import QtQuick

Text {
    property bool strong: false
    color: Theme.text
    font.family: Theme.body
    font.pixelSize: 14
    font.weight: strong ? Font.DemiBold : Font.Normal
    elide: Text.ElideRight
    horizontalAlignment: Text.AlignLeft
    verticalAlignment: Text.AlignVCenter
    textFormat: Text.PlainText
}
