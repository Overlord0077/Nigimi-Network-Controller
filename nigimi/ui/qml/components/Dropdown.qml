import QtQuick
import QtQuick.Controls.Basic as C

C.ComboBox {
    id: root
    implicitHeight: 42
    implicitWidth: 220
    font.family: Theme.body
    font.pixelSize: 14
    background: NeonRect {
        radius: 12
        spread: 8
        stroke: 1.2
        colorA: root.activeFocus || root.popup.visible ? Theme.accent : Theme.lineHi
        colorB: root.activeFocus || root.popup.visible ? Theme.accent2 : Theme.lineHi
        lineAlpha: root.hovered || root.popup.visible ? 1 : 0.7
        fillA: Theme.well
        glow: root.popup.visible ? 0.35 : 0
    }
    contentItem: Label {
        leftPadding: 14
        rightPadding: 34
        text: root.displayText
    }
    indicator: Icon {
        x: root.width - width - 13
        anchors.verticalCenter: parent.verticalCenter
        name: "chevron-down"
        size: 17
        color: root.hovered ? Theme.accent : Theme.dim
        rotation: root.popup.visible ? 180 : 0
        Behavior on rotation { NumberAnimation { duration: 160 } }
    }
    delegate: C.ItemDelegate {
        id: item
        required property var model
        required property int index
        width: ListView.view ? ListView.view.width : root.width
        height: 38
        highlighted: root.highlightedIndex === index
        background: Rectangle {
            radius: 9
            color: item.highlighted ? Theme.alpha(Theme.accent, 0.16) : "transparent"
        }
        contentItem: Label {
            leftPadding: 6
            text: item.model[root.textRole]
            color: root.currentIndex === item.index ? Theme.accent : Theme.text
            font.weight: root.currentIndex === item.index ? Font.DemiBold : Font.Normal
        }
    }
    popup: C.Popup {
        y: root.height + 6
        width: root.width
        padding: 6
        implicitHeight: Math.min(contentItem.implicitHeight + 12, 320)
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
            C.ScrollBar.vertical: ThinBar {}
        }
        background: NeonRect {
            radius: 13
            spread: 10
            stroke: 1.2
            fillA: Theme.panel
            glow: 0.30
        }
    }
}
