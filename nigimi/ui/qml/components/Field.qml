import QtQuick
import QtQuick.Controls.Basic as C

C.TextField {
    id: root
    property string icon: ""
    property bool bad: false
    implicitHeight: 42
    leftPadding: icon !== "" && !Tr.rtl ? 42 : 14
    rightPadding: icon !== "" && Tr.rtl ? 42 : 14
    color: Theme.text
    placeholderTextColor: Theme.faint
    selectionColor: Theme.alpha(Theme.accent, 0.45)
    selectedTextColor: Theme.text
    font.family: Theme.body
    font.pixelSize: 14
    verticalAlignment: TextInput.AlignVCenter
    background: NeonRect {
        radius: 12
        spread: 8
        stroke: 1.2
        colorA: root.bad ? Theme.mute : (root.activeFocus ? Theme.accent : Theme.lineHi)
        colorB: root.bad ? Theme.mute : (root.activeFocus ? Theme.accent2 : Theme.lineHi)
        lineAlpha: root.activeFocus || root.bad ? 1 : (root.hovered ? 0.95 : 0.7)
        fillA: Theme.well
        glow: root.activeFocus ? 0.38 : 0
        Behavior on glow { NumberAnimation { duration: 180 } }
    }
    Icon {
        visible: root.icon !== ""
        anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter }
        name: root.icon
        size: 17
        color: root.activeFocus ? Theme.accent : Theme.faint
    }
}
