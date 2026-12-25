import QtQuick

// Живой фон. У всех видов одни и те же настройки, меняется только шейдер.
ShaderEffect {
    id: root
    property string name: "aurora"
    property string drawn: "aurora"
    property real zoom: 1  // в маленькой карточке показываем то же, что в окне, только дальше
    property real time: Clock.time
    property size size: Qt.size(width * zoom, height * zoom)
    property real power: 0
    property vector2d origin: Qt.vector2d(size.width * 0.5, size.height * 0.4)
    property color colorA: Theme.accent
    property color colorB: Theme.accent2
    property color base: Theme.bg
    property real corner: 0
    property color colorC: Theme.spark
    property color far: Theme.far
    readonly property string wanted: Theme.backdrops.indexOf(name) >= 0 ? name : "aurora"
    fragmentShader: Qt.resolvedUrl("../../shaders/back_" + drawn + ".frag.qsb")
    Behavior on power { NumberAnimation { duration: 1200; easing.type: Easing.InOutQuad } }

    Component.onCompleted: drawn = wanted
    onWantedChanged: Theme.motion ? change.restart() : drawn = wanted
    SequentialAnimation {
        id: change
        NumberAnimation { target: root; property: "opacity"; to: 0; duration: 180 }
        ScriptAction { script: root.drawn = root.wanted }
        NumberAnimation { target: root; property: "opacity"; to: 1; duration: 420; easing.type: Easing.OutCubic }
    }
}
