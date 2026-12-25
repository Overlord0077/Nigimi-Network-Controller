import QtQuick

// Главная кнопка программы: магический круг, который заводит игровой режим.
FocusScope {
    id: root
    property bool active: false
    property bool busy: false
    property string caption: ""
    property string stateText: ""
    property string hint: ""
    signal triggered()

    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: caption + ". " + stateText.replace("\n", " ")
    Accessible.onPressAction: root.triggered()
    Keys.onReturnPressed: root.triggered()
    Keys.onSpacePressed: root.triggered()

    property real power: active ? 1 : 0
    property real hover: area.containsMouse || activeFocus ? 1 : 0
    property real press: area.pressed ? 1 : 0
    property real pulse: 0
    property real spin: 0
    property real speed: (busy ? 7.0 : 1.0) + power * 2.2 + hover * 1.0
    Behavior on power { NumberAnimation { duration: 900; easing.type: Easing.InOutCubic } }
    Behavior on hover { NumberAnimation { duration: 260 } }
    Behavior on press { NumberAnimation { duration: 120 } }
    Behavior on speed { NumberAnimation { duration: 900; easing.type: Easing.InOutQuad } }

    Connections {
        target: Clock
        function onTimeChanged() { root.spin += 0.033 * root.speed }
    }
    onActiveChanged: wave.restart()
    NumberAnimation { id: wave; target: root; property: "pulse"; from: 0.001; to: 1; duration: 1300; easing.type: Easing.OutQuad }

    scale: 1 - press * 0.018

    ShaderEffect {
        id: fx
        anchors.centerIn: parent
        width: Math.min(root.width, root.height) * 1.22
        height: width
        property real time: Clock.time
        property size size: Qt.size(width, height)
        property real power: root.power
        property real hover: root.hover
        property real press: root.press
        property real pulse: root.pulse
        property real spin: root.spin
        property real scaleR: 0.82
        property color colorA: Theme.accent
        property color colorB: Theme.accent2
        property color colorC: Theme.spark
        property color colorOn: Theme.ok
        property color base: Theme.bg
        fragmentShader: "../../shaders/core.frag.qsb"
    }

    Column {
        anchors.centerIn: parent
        spacing: 3
        width: parent.width * 0.36
        Icon {
            anchors.horizontalCenter: parent.horizontalCenter
            name: "power"
            size: 26
            weight: 1.8
            color: root.active ? Theme.ok : Theme.accent
        }
        Heading {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            text: root.stateText
            font.pixelSize: lineCount > 1 ? 23 : 27
            font.weight: Font.Bold
            fontSizeMode: Text.HorizontalFit
            minimumPixelSize: 14
            lineHeight: 0.92
            color: Theme.text
        }
        Label {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            text: root.caption
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            font.pixelSize: 11
            font.weight: Font.Medium
            font.letterSpacing: 0.6
            color: Theme.mix(Theme.dim, root.active ? Theme.ok : Theme.accent, 0.35)
        }
    }

    MouseArea {
        id: area
        anchors.centerIn: parent
        width: Math.min(root.width, root.height)
        height: width
        hoverEnabled: true
        cursorShape: containsMouse ? Qt.PointingHandCursor : Qt.ArrowCursor
        enabled: !root.busy
        onClicked: root.triggered()
    }
}
