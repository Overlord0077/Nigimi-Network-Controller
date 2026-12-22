import QtQuick
import "../components"

// Настройки мини-панели. Сама она в это время лежит на экране, и каждое изменение видно на ней.
Item {
    id: tab
    readonly property int gap: Theme.gap
    readonly property bool live: visible && Window.active
    onLiveChanged: Overlay.edit(live)
    Component.onDestruction: Overlay.edit(false)

    Card {
        id: left
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
        width: (parent.width - tab.gap) / 2
        padding: 12
        Column {
            id: where
            anchors { left: parent.left; right: parent.right; leftMargin: 6; rightMargin: 6; top: parent.top }
            OptionRow { icon: "picture-in-picture-2"; title: Tr.s.mini; text: Tr.s.strip_text
                NeonSwitch { checked: Settings.miniVisible; label: Tr.s.mini; onToggled: App.toggleMini() } }
            OptionRow { icon: "eye"; title: Tr.s.mini_when; enabled: Settings.miniVisible
                Segmented {
                    value: Settings.miniWhen
                    options: [{ key: "always", text: Tr.s.mini_when_always }, { key: "game", text: Tr.s.mini_when_game }, { key: "desk", text: Tr.s.mini_when_desk }]
                    onPicked: (key) => Settings.set("mini_when", key)
                } }
            OptionRow { icon: "sparkles"; title: Tr.s.strip_auto; text: Tr.s.strip_auto_text; enabled: Settings.miniVisible; divider: false
                NeonSwitch { checked: Overlay.auto; label: Tr.s.strip_auto; onToggled: Overlay.setAuto(!Overlay.auto) } }
        }
        Item {
            anchors { left: parent.left; right: parent.right; top: where.bottom; bottom: drag.top; leftMargin: 6; rightMargin: 6; topMargin: 12; bottomMargin: 12 }
            ScreenMap {
                anchors.centerIn: parent
                width: parent.width
                height: Math.min(parent.height, width * 9 / 16 + 14)
                enabled: Settings.miniVisible
                opacity: enabled ? 1 : 0.45
                value: Overlay.spot
                mark: Overlay.mark
                onPicked: (spot) => Overlay.tune("spot", spot)
            }
        }
        Row {
            id: drag
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 6; rightMargin: 6; bottomMargin: 4 }
            spacing: 10
            opacity: Settings.miniVisible ? 1 : 0.45
            Icon { id: palm; anchors.verticalCenter: parent.verticalCenter; name: "hand"; size: 18; color: Theme.accent }
            Label { width: parent.width - palm.width - parent.spacing; text: Tr.s.strip_drag; color: Theme.dim; font.pixelSize: 13; lineHeight: 1.15; wrapMode: Text.WordWrap; elide: Text.ElideNone }
        }
    }
    Card {
        id: right
        anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
        width: left.width
        padding: 12
        enabled: Settings.miniVisible
        opacity: enabled ? 1 : 0.45
        Column {
            id: looks
            anchors { left: parent.left; right: parent.right; leftMargin: 6; rightMargin: 6; top: parent.top }
            OptionRow { icon: "palette"; title: Tr.s.strip_shape
                Segmented {
                    value: Overlay.kind
                    options: [{ key: "row", text: Tr.s.strip_row }, { key: "column", text: Tr.s.strip_column }, { key: "card", text: Tr.s.strip_card }]
                    onPicked: (key) => Overlay.tune("look", key)
                } }
            OptionRow { icon: "move"; title: Tr.s.strip_size
                NeonSlider { width: 190; from: 0.8; to: 1.8; stepSize: 0.05; value: Overlay.zoom; onMoved: Overlay.tune("scale", value) } }
            OptionRow { icon: "layers"; title: Tr.s.strip_back; text: Tr.s.strip_back_text
                NeonSlider { width: 190; from: 0; to: 1; value: Overlay.back; onMoved: Overlay.tune("back", value) } }
            OptionRow { icon: "gauge"; title: "FPS"; text: Tr.s["strip_fps_" + Settings.stripFps]; divider: false
                Segmented {
                    value: Settings.stripFps
                    options: [{ key: "game", text: Tr.s.strip_game }, { key: "screen", text: Tr.s.strip_screen }, { key: "both", text: Tr.s.strip_both }]
                    onPicked: (key) => Settings.set("strip_fps", key)
                } }
        }
        Label { id: what; anchors { left: parent.left; top: looks.bottom; leftMargin: 6; topMargin: 8 } text: Tr.s.strip_shown; font.weight: Font.Medium }
        Flow {
            id: chips
            anchors { left: parent.left; right: parent.right; top: what.bottom; leftMargin: 6; rightMargin: 6; topMargin: 10 }
            spacing: 7
            Repeater {
                model: ["fps", "low", "ping", "gpu", "vram", "cpu", "ram", "net", "clock"]
                Chip {
                    required property string modelData
                    selectable: true
                    text: Tr.s["strip_item_" + modelData]
                    selected: Settings.stripItems.indexOf(modelData) >= 0
                    onClicked: Overlay.toggleItem(modelData)
                }
            }
        }
        Label {
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 6; rightMargin: 6; bottomMargin: 4 }
            text: Tr.f("strip_note", { key: Settings.hotkeyStrip || "–" })
            color: Theme.faint
            font.pixelSize: 12
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
        }
    }
}
