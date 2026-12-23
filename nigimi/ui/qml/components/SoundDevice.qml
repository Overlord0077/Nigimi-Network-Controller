import QtQuick

// Выбор микрофона или наушников. Имена у них длинные, поэтому список шире самого поля.
Dropdown {
    id: root
    property string icon: ""
    property var list: []
    property string value: ""
    signal picked(string key)
    model: list
    textRole: "text"
    valueRole: "key"
    currentIndex: list.findIndex((one) => one.key === root.value)
    displayText: currentIndex >= 0 ? currentText : "–"
    onActivated: (index) => root.picked(root.list[index].key)
    popup.width: Math.max(width, 380)
    popup.x: width - popup.width
    contentItem: Item {
        LayoutMirroring.enabled: false
        LayoutMirroring.childrenInherit: true
        Icon { id: glyph; visible: root.icon !== ""; anchors { left: parent.left; leftMargin: 13; verticalCenter: parent.verticalCenter } name: root.icon; size: 17; color: Theme.accent }
        Label { anchors { left: glyph.visible ? glyph.right : parent.left; leftMargin: glyph.visible ? 10 : 14; right: parent.right; rightMargin: 34; verticalCenter: parent.verticalCenter } text: root.displayText }
    }
}
