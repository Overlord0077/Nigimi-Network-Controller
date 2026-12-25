import QtQuick

// Одна цифра мини-панели: значок, число, подпись. key: что показать.
Row {
    id: cell
    required property string key
    required property MiniData data_
    property real zoom: 1
    readonly property bool main: key === "fps"
    width: Math.max(implicitWidth, data_.room(key) * zoom)
    spacing: 5 * zoom

    Icon {
        anchors.verticalCenter: parent.verticalCenter
        visible: cell.data_.icon(cell.key) !== ""
        name: cell.data_.icon(cell.key) || "circle"
        size: (cell.main ? 15 : 13) * cell.zoom
        weight: 2.4
        color: cell.data_.hue(cell.key)
    }
    Label {
        anchors.verticalCenter: parent.verticalCenter
        visible: cell.key === "low"
        text: "1%"
        font.pixelSize: 10.5 * cell.zoom
        font.weight: Font.DemiBold
        color: Theme.dim
        style: Text.Outline
        styleColor: "#b0000000"
    }
    MiniText {
        anchors.verticalCenter: parent.verticalCenter
        text: cell.data_.value(cell.key)
        font.pixelSize: (cell.main ? 18 : 13) * cell.zoom
        color: cell.data_.tone(cell.key)
    }
    Label {
        anchors.verticalCenter: parent.verticalCenter
        visible: text !== ""
        text: cell.data_.unit(cell.key)
        font.pixelSize: 10.5 * cell.zoom
        font.weight: Font.DemiBold
        color: Theme.dim
        style: Text.Outline
        styleColor: "#b0000000"
    }
    // рядом с кадрами игры те, что успевает показать монитор
    Icon {
        anchors.verticalCenter: parent.verticalCenter
        visible: cell.main && cell.data_.both
        name: cell.data_.icon("beside")
        size: 13 * cell.zoom
        weight: 2.4
        color: cell.data_.hue(cell.key)
    }
    MiniText {
        anchors.verticalCenter: parent.verticalCenter
        visible: cell.main && cell.data_.both
        text: Fmt.ms(cell.data_.beside)
        font.pixelSize: 13 * cell.zoom
        color: cell.data_.counting ? Theme.text : Theme.dim
    }
}
