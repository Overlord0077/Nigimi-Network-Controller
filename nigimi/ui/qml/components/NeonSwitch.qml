import QtQuick

FocusScope {
    id: root
    property bool checked: false
    property bool busy: false
    property color tone: Theme.accent
    property string label: ""
    signal toggled(bool value)

    implicitWidth: 52
    implicitHeight: 28
    opacity: enabled ? 1 : 0.4
    activeFocusOnTab: true
    Accessible.role: Accessible.CheckBox
    Accessible.name: label
    Accessible.checked: checked
    Accessible.onPressAction: root.toggled(!root.checked)
    Keys.onSpacePressed: root.toggled(!root.checked)
    Keys.onReturnPressed: root.toggled(!root.checked)

    property real on: checked ? 1 : 0
    Behavior on on { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

    NeonRect {
        anchors.fill: parent
        radius: height / 2
        spread: 8
        stroke: root.activeFocus ? 2 : 1.3
        colorA: Theme.mix(Theme.lineHi, root.tone, root.on)
        colorB: Theme.mix(Theme.lineHi, root.tone === Theme.accent ? Theme.accent2 : root.tone, root.on)
        fillA: Theme.alpha(Theme.mix(Theme.surfaceSolid, root.tone, root.on * 0.34), 0.95)
        fillB: Theme.alpha(Theme.mix(Theme.surfaceSolid, root.tone, root.on * 0.20), 0.95)
        glow: root.on * (area.containsMouse ? 0.85 : 0.5) + (area.containsMouse ? 0.08 : 0)
        inner: root.on * 0.35
        sweep: root.busy ? 1 : 0
    }
    Rectangle {
        id: knob
        width: 18; height: 18; radius: 9
        y: (parent.height - height) / 2
        x: 5 + (parent.width - width - 10) * root.on
        color: Theme.mix(Qt.color("#7c88a8"), Qt.color("#ffffff"), root.on)
        Rectangle {
            anchors.centerIn: parent
            width: 34; height: 34; radius: 17
            visible: root.on > 0.02
            opacity: root.on * 0.35
            gradient: null
            color: "transparent"
            border.width: 0
        }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        anchors.margins: -6
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        enabled: root.enabled && !root.busy
        onClicked: root.toggled(!root.checked)
    }
}
