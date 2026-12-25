import QtQuick

// Кнопка трёх видов: solid (залита светом), outline (неоновый контур), quiet (тихая).
FocusScope {
    id: root
    property string text: ""
    property string icon: ""
    property string kind: "outline"
    property color tone: Theme.accent
    property color tone2: tone === Theme.accent ? Theme.accentLow : tone
    property bool busy: false
    property bool compact: false
    property real fontSize: compact ? 13 : 14
    signal clicked()

    readonly property bool hovered: area.containsMouse && enabled
    readonly property bool down: area.pressed && enabled
    readonly property bool solid: kind === "solid"
    readonly property bool quiet: kind === "quiet"

    implicitHeight: compact ? 34 : 42
    implicitWidth: row.implicitWidth + (text === "" ? (compact ? 16 : 22) : (compact ? 26 : 36))
    opacity: enabled ? 1 : 0.42
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.onPressAction: root.clicked()
    Keys.onReturnPressed: root.clicked()
    Keys.onSpacePressed: root.clicked()

    scale: down ? 0.97 : 1
    Behavior on scale { NumberAnimation { duration: 110; easing.type: Easing.OutCubic } }

    NeonRect {
        anchors.fill: parent
        radius: Math.min(12, height / 2)
        colorA: root.tone
        colorB: root.tone2
        stroke: root.activeFocus ? 2 : 1.3
        lineAlpha: root.quiet ? (root.hovered ? 0.55 : (root.activeFocus ? 0.8 : 0.0)) : (root.solid ? 1.0 : (root.hovered ? 1.0 : 0.78))
        fillA: root.solid ? Theme.alpha(root.tone, root.hovered ? 0.98 : 0.88)
                          : (root.quiet ? Theme.alpha(root.tone, root.hovered ? 0.10 : 0.0)
                                        : Theme.alpha(root.tone, root.hovered ? 0.18 : 0.07))
        fillB: root.solid ? Theme.alpha(Theme.mix(root.tone, root.tone2, 0.72), root.hovered ? 0.98 : 0.88)
                          : (root.quiet ? fillA : Theme.alpha(root.tone2, root.hovered ? 0.16 : 0.05))
        glow: !root.enabled || root.quiet ? 0 : (root.solid ? (root.hovered ? 0.95 : 0.55) : (root.hovered ? 0.70 : 0.26))
        inner: root.solid || root.quiet ? 0 : (root.hovered ? 0.30 : 0.14)
        spread: root.compact ? 8 : 11
        sweep: root.enabled && !root.quiet && (root.hovered || root.busy) ? 1 : 0
        Behavior on glow { NumberAnimation { duration: 180 } }
        Behavior on inner { NumberAnimation { duration: 180 } }
        Behavior on lineAlpha { NumberAnimation { duration: 140 } }
        Behavior on sweep { NumberAnimation { duration: 260 } }
    }

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 9
        Icon {
            id: glyph
            visible: root.icon !== "" || root.busy
            anchors.verticalCenter: parent.verticalCenter
            name: root.busy ? "loader-circle" : root.icon
            size: root.compact ? 15 : 17
            weight: 2
            color: label.color
            RotationAnimation on rotation {
                running: root.busy
                onStopped: glyph.rotation = 0
                loops: Animation.Infinite
                from: 0; to: 360; duration: 900
            }
        }
        Label {
            id: label
            visible: root.text !== ""
            anchors.verticalCenter: parent.verticalCenter
            text: root.text
            strong: true
            font.pixelSize: root.fontSize
            color: root.solid ? Theme.onAccent : (root.quiet ? (root.hovered ? Theme.text : Theme.dim) : Theme.mix(Theme.text, root.tone, 0.18))
        }
    }

    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: { root.forceActiveFocus(Qt.MouseFocusReason); root.focus = false; root.clicked() }
    }
}
