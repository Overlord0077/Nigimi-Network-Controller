import QtQuick

// Вопрос перед действием, которое задевает систему.
Item {
    id: root
    visible: opacity > 0
    opacity: 0
    property var options: ({})
    property bool shown: false
    readonly property color tone: options.danger ? Theme.mute : Theme.accent
    Behavior on opacity { NumberAnimation { duration: 160 } }

    // options: title, text, accept, danger, onAccept
    function ask(o) { options = o; shown = true; opacity = 1; yes.forceActiveFocus() }
    function close() { shown = false; opacity = 0 }

    Rectangle { anchors.fill: parent; color: Theme.veil }
    MouseArea { anchors.fill: parent; hoverEnabled: true; enabled: root.shown; onClicked: root.close(); onWheel: (w) => w.accepted = true }
    Keys.onEscapePressed: root.close()

    Item {
        anchors.centerIn: parent
        width: 460
        height: box.implicitHeight + 52
        scale: root.shown ? 1 : 0.96
        Behavior on scale { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        NeonRect { anchors.fill: parent; radius: 20; stroke: 1.4; spread: 20; glow: 0.45; colorA: root.tone; colorB: root.options.danger ? root.tone : Theme.accent2; fillA: Theme.panel; fillB: Theme.alpha(Theme.far, 0.98) }
        MouseArea { anchors.fill: parent }
        Column {
            id: box
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 26 }
            spacing: 14
            Heading { width: parent.width; text: root.options.title || ""; wrapMode: Text.WordWrap; font.pixelSize: 19 }
            Label { width: parent.width; text: root.options.text || ""; wrapMode: Text.WordWrap; elide: Text.ElideNone; color: Theme.dim; lineHeight: 1.25 }
            Item { width: 1; height: 4 }
            Row {
                anchors.right: parent.right
                spacing: 12
                NeonButton { kind: "quiet"; text: Tr.s.cancel; onClicked: root.close() }
                NeonButton {
                    id: yes
                    kind: "solid"
                    tone: root.tone
                    text: root.options.accept || Tr.s.ok
                    onClicked: { var act = root.options.onAccept; root.close(); if (act) act() }
                }
            }
        }
    }
}
