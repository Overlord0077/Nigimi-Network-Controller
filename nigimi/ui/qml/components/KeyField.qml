import QtQuick

// Поле горячей клавиши: нажал, потом нажал нужное сочетание.
FocusScope {
    id: root
    property string value: ""
    property string error: ""
    property bool recording: false
    property string refusal: Tr.s.key_bad  // что сказать, если нажатая клавиша одна не годится
    property bool refused: false
    property var read: (event) => App.keyName(event.key, event.nativeScanCode, event.modifiers)
    signal picked(string value)
    width: 190
    height: 38
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: value

    onRecordingChanged: { refused = false; App.recordKeys(recording) }
    onActiveFocusChanged: if (!activeFocus) recording = false
    Component.onDestruction: if (recording) App.recordKeys(false)

    Keys.onPressed: (event) => {
        if (!recording) {
            if (event.key === Qt.Key_Return || event.key === Qt.Key_Space) { recording = true; event.accepted = true }
            return
        }
        event.accepted = true
        const lone = !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier | Qt.MetaModifier))
        if (lone && event.key === Qt.Key_Escape) { recording = false; return }
        if (lone && (event.key === Qt.Key_Backspace || event.key === Qt.Key_Delete)) { recording = false; root.picked(""); return }
        const text = root.read(event)
        if (text !== "") { recording = false; root.picked(text) }
        else if (event.key < Qt.Key_Shift || (event.key > Qt.Key_Alt && event.key !== Qt.Key_AltGr)) refused = true
    }

    NeonRect {
        anchors.fill: parent
        radius: 11
        spread: 9
        stroke: 1.3
        colorA: root.error !== "" ? Theme.mute : (root.recording || root.activeFocus ? Theme.accent : Theme.lineHi)
        colorB: root.error !== "" ? Theme.mute : (root.recording || root.activeFocus ? Theme.accent2 : Theme.lineHi)
        lineAlpha: root.recording || root.error !== "" ? 1 : (area.containsMouse ? 0.95 : 0.7)
        fillA: root.recording ? Theme.alpha(Theme.accent, 0.12) : Theme.well
        glow: root.recording ? 0.6 : 0
        sweep: root.recording ? 1 : 0
    }
    Row {
        anchors { centerIn: parent; horizontalCenterOffset: -clear.width / 2 }
        spacing: 6
        scale: Math.min(1, (root.width - clear.width - 12) / Math.max(1, implicitWidth))
        LayoutMirroring.enabled: false
        visible: !root.recording && root.value !== ""
        Repeater {
            model: root.value === "" ? [] : root.value.split("+")
            Rectangle {
                required property string modelData
                width: Math.max(24, key.implicitWidth + 14)
                height: 24
                radius: 6
                color: Theme.alpha(Theme.accent, 0.10)
                border.width: 1
                border.color: Theme.alpha(Theme.accent, 0.35)
                Label { id: key; anchors.centerIn: parent; text: parent.modelData === "NumPlus" ? "Num+" : parent.modelData; font.pixelSize: 12; font.weight: Font.Medium }
            }
        }
    }
    Label {
        anchors.centerIn: parent
        visible: root.recording || root.value === ""
        width: Math.min(implicitWidth, root.width - 12)
        fontSizeMode: Text.HorizontalFit
        minimumPixelSize: 9
        text: !root.recording ? Tr.s.key_none : root.refused && root.refusal !== "" ? root.refusal : Tr.s.key_press
        font.pixelSize: 12
        color: !root.recording ? Theme.faint : root.refused && root.refusal !== "" ? Theme.mute : Theme.accent
    }
    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { root.forceActiveFocus(); root.recording = !root.recording } }
    Item {
        id: clear
        visible: !root.recording && root.value !== ""
        anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
        width: visible ? 28 : 0
        Accessible.role: Accessible.Button
        Accessible.name: Tr.s.key_clear
        Accessible.onPressAction: root.picked("")
        Icon { anchors.centerIn: parent; name: "x"; size: 14; weight: 2.2; color: wipe.containsMouse ? Theme.mute : Theme.faint }
        MouseArea { id: wipe; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.picked("") }
        Tip { text: Tr.s.key_clear; shown: wipe.containsMouse }
    }
    Tip { text: root.error !== "" ? root.error : Tr.s.key_tip; shown: area.containsMouse && !wipe.containsMouse && !root.recording }
}
