import QtQuick
import "../components"

// Мини-панель: как она выглядит в игре и что показывает.
Item {
    id: tab
    readonly property int gap: Theme.gap
    readonly property bool strip: Settings.miniGame === "strip"
    readonly property string spot: Overlay.spot
    // пока человек настраивает, полоска лежит на экране по-настоящему и меняется на глазах
    readonly property bool live: visible && Window.active
    onLiveChanged: Overlay.edit(live)
    Component.onDestruction: Overlay.edit(false)

    // --- живой пример ------------------------------------------------------------------
    Card {
        id: stage
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: Math.max(150, tab.height - options.height - tab.gap)
        padding: 0
        Item {
            anchors { fill: parent; margins: 1 }
            clip: true
            Rectangle {
                anchors.fill: parent
                radius: Theme.radius - 1
                gradient: Gradient {
                    GradientStop { position: 0; color: Theme.mix(Theme.bg, Theme.accent2, 0.34) }
                    GradientStop { position: 0.55; color: Theme.mix(Theme.bg, Theme.accent, 0.20) }
                    GradientStop { position: 0.56; color: Theme.mix(Theme.bg, Theme.accent, 0.07) }
                    GradientStop { position: 1; color: Theme.mix(Theme.bg, Theme.accent2, 0.05) }
                }
            }
            Column {
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 20 }
                spacing: 6
                Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: Tr.s.strip_sample; color: Theme.alpha(Theme.text, 0.28); font.pixelSize: 13 }
                Label {
                    width: parent.width
                    visible: Settings.miniVisible && tab.strip
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: Game.gameName === "" ? Tr.s.strip_no_game
                        : (tab.spot === "off" ? Tr.f("strip_hidden", { key: Settings.hotkeyStrip || "–" })
                                              : Tr.f("strip_now", { name: Game.gameName, spot: Tr.s["spot_" + tab.spot].toLowerCase() }))
                    color: Game.gameName === "" ? Theme.dim : Theme.ok
                    font.pixelSize: 13
                }
            }
            GameStrip {
                sample: true
                visible: Settings.miniVisible && tab.strip && tab.spot !== "off"
                x: tab.spot.indexOf("l") >= 0 ? 10 : (tab.spot.indexOf("r") >= 0 ? parent.width - width - 10 : (parent.width - width) / 2)
                y: tab.spot[0] === "b" ? parent.height - height - 10 : 10
                width: implicitWidth
                height: implicitHeight
            }
        }
    }
    Row {
        id: options
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        // высоту задаёт та карточка, которой нужно больше места
        height: Math.max(how.implicitHeight + 24, 2 * right.padding + looks.height + chips.implicitHeight + note.implicitHeight + 28)
        spacing: tab.gap
        Card {
            id: left
            width: (parent.width - tab.gap) / 2
            height: options.height
            padding: 12
            Column {
                id: how
                anchors { left: parent.left; right: parent.right; leftMargin: 6; rightMargin: 6 }
                OptionRow { icon: "picture-in-picture-2"; title: Tr.s.mini; text: Tr.s.strip_text
                    NeonSwitch { checked: Settings.miniVisible; label: Tr.s.mini; onToggled: App.toggleMini() } }
                OptionRow { icon: "gamepad-2"; title: Tr.s.strip_in_game; enabled: Settings.miniVisible
                    Segmented {
                        value: Settings.miniGame
                        options: [{ key: "strip", text: Tr.s.strip_kind_strip }, { key: "panel", text: Tr.s.strip_kind_panel }, { key: "off", text: Tr.s.strip_kind_off }]
                        onPicked: (key) => Settings.set("mini_game", key)
                    } }
                OptionRow { icon: "gauge"; title: "FPS"; text: Tr.s["strip_fps_" + Settings.stripFps]; enabled: Settings.miniVisible && tab.strip
                    Segmented {
                        value: Settings.stripFps
                        options: [{ key: "game", text: Tr.s.strip_game }, { key: "screen", text: Tr.s.strip_screen }, { key: "both", text: Tr.s.strip_both }]
                        onPicked: (key) => Settings.set("strip_fps", key)
                    } }
                OptionRow { icon: "eye"; title: Tr.s.strip_panel_back; text: Tr.s.strip_panel_back_text; enabled: Settings.miniVisible; divider: false
                    NeonSlider { width: 130; from: 0.35; to: 1; value: Settings.miniOpacity; onMoved: Settings.set("mini_opacity", value) } }
            }
        }
        Card {
            id: right
            width: left.width
            height: options.height
            enabled: Settings.miniVisible && tab.strip
            opacity: enabled ? 1 : 0.45
            SpotPicker { id: spots; anchors { left: parent.left; top: parent.top } width: Math.min(208, Math.round(right.width * 0.4)); height: looks.height; value: tab.spot; onPicked: (spot) => Overlay.tune("spot", spot) }
            Column {
                id: looks
                readonly property real names: Math.max(shape.implicitWidth, size.implicitWidth, fill.implicitWidth)
                anchors { left: spots.right; leftMargin: 18; right: parent.right; top: parent.top }
                height: 142  // одна и та же в обоих режимах, чтобы страница не прыгала
                spacing: 6
                Segmented {
                    value: Overlay.auto
                    options: [{ key: true, icon: "sparkles", text: Tr.s.strip_auto }, { key: false, icon: "sliders-horizontal", text: Tr.s.strip_hand }]
                    onPicked: (key) => Overlay.setAuto(key)
                }
                Label {
                    visible: Overlay.auto
                    width: parent.width
                    topPadding: 4
                    text: Tr.s.strip_auto_text
                    color: Theme.dim
                    font.pixelSize: 13
                    lineHeight: 1.15
                    wrapMode: Text.WordWrap
                    elide: Text.ElideNone
                }
                Row {
                    visible: !Overlay.auto
                    spacing: 10
                    Label { id: shape; width: looks.names; anchors.verticalCenter: parent.verticalCenter; text: Tr.s.strip_shape; color: Theme.dim; font.pixelSize: 13 }
                    Segmented {
                        value: Overlay.column
                        options: [{ key: false, text: Tr.s.strip_row }, { key: true, text: Tr.s.strip_column }]
                        onPicked: (key) => Overlay.tune("column", key)
                    }
                }
                Row {
                    visible: !Overlay.auto
                    spacing: 10
                    Label { id: size; width: looks.names; anchors.verticalCenter: parent.verticalCenter; text: Tr.s.strip_size; color: Theme.dim; font.pixelSize: 13 }
                    NeonSlider { width: looks.width - looks.names - 10; from: 0.8; to: 1.8; stepSize: 0.05; value: Overlay.zoom; onMoved: Overlay.tune("scale", value) }
                }
                Row {
                    visible: !Overlay.auto
                    spacing: 10
                    Label { id: fill; width: looks.names; anchors.verticalCenter: parent.verticalCenter; text: Tr.s.strip_back; color: Theme.dim; font.pixelSize: 13 }
                    NeonSlider { width: looks.width - looks.names - 10; from: 0; to: 1; value: Overlay.back; onMoved: Overlay.tune("back", value) }
                }
            }
            Flow {
                id: chips
                anchors { left: parent.left; right: parent.right; top: looks.bottom; topMargin: 14 }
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
            Label { id: note; anchors { left: parent.left; right: parent.right; bottom: parent.bottom } text: Tr.f("strip_note", { key: Settings.hotkeyStrip || "–" }); color: Theme.faint; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone }
        }
    }
}
