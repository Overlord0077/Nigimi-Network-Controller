import QtQuick

// Число поверх чего угодно: тёмная обводка держит его и на снегу, и на белом окне.
Text {
    font.family: Theme.display
    font.weight: Font.Bold
    color: Theme.text
    style: Text.Outline
    styleColor: "#c0000000"
    textFormat: Text.PlainText
}
