import QtQuick
import "../components"

// Настройки съёмки, короткая инструкция и что делать с чёрным видео.
Scroller {
    id: tab
    readonly property int gap: Theme.gap
    anchors { fill: parent; leftMargin: -20; rightMargin: -20; topMargin: -12 }
    pad: 20
    spacing: tab.gap
    Component.onCompleted: { Video.refresh(); Tweaks.refresh() }

    Row {
        width: parent.width
        spacing: tab.gap
        Column {
            id: left
            z: 1  // подсказка у поля с клавишами ложится поверх соседней колонки
            width: Math.round((parent.width - tab.gap) * 0.56)
            spacing: tab.gap
            Card {
                width: parent.width
                height: keys.implicitHeight + 24
                padding: 12
                z: 1
                Column {
                    id: keys
                    anchors { left: parent.left; right: parent.right; leftMargin: 6; rightMargin: 6 }
                    Repeater {
                        model: [{ key: "film", icon: "video" }, { key: "film_keep", icon: "history" }]
                        OptionRow {
                            id: one
                            required property var modelData
                            required property int index
                            readonly property string wrong: App.keyErrors[modelData.key] || ""
                            readonly property var held: ({ film: Settings.hotkeyFilm, film_keep: Settings.hotkeyFilmKeep })
                            icon: modelData.icon
                            title: Tr.s["key_" + modelData.key]
                            text: wrong !== "" ? wrong : Tr.s["key_" + modelData.key + "_text"]
                            tone: wrong !== "" ? Theme.mute : Theme.accent
                            divider: index < 1
                            KeyField { value: one.held[one.modelData.key]; error: one.wrong; onPicked: (v) => Settings.set("hotkey_" + one.modelData.key, v) }
                        }
                    }
                }
            }
            Card {
                width: parent.width
                height: ways.implicitHeight + 24
                padding: 12
                Column {
                    id: ways
                    anchors { left: parent.left; right: parent.right; leftMargin: 6; rightMargin: 6 }
                    OptionRow { icon: "folder"; title: Tr.s.vid_folder; text: Video.folder
                        TitleButton { anchors.verticalCenter: parent.verticalCenter; icon: "folder-open"; tip: Tr.s.vid_folder_open; onClicked: Video.openFolder() }
                        NeonButton { compact: true; text: Tr.s.vid_folder_pick; onClicked: Video.chooseFolder() } }
                    OptionRow { icon: "mic"; z: 1; title: Tr.s.vid_mic; text: Tr.s.vid_mic_text
                        SoundDevice { width: 224; list: Mic.mics; value: Mic.mic; enabled: Mic.busy === ""; onPicked: (key) => Mic.setMic(key) } }
                    OptionRow { icon: "wind"; title: Tr.s.vid_clean; text: Tr.s.vid_clean_text
                        NeonSwitch { checked: Mic.clean; label: Tr.s.vid_clean; onToggled: (v) => Mic.setClean(v) } }
                    OptionRow { icon: "mouse-pointer-2"; title: Tr.s.vid_cursor
                        NeonSwitch { checked: Video.cursor; label: Tr.s.vid_cursor; onToggled: (v) => Video.tune("cursor", v) } }
                    OptionRow { icon: "picture-in-picture-2"; title: Tr.s.vid_lamp; text: Tr.s.vid_lamp_text
                        NeonSwitch { checked: Settings.stripCam; label: Tr.s.vid_lamp; onToggled: (v) => Settings.set("strip_cam", v) } }
                    OptionRow { icon: Video.card !== "" ? "gpu" : "cpu"; divider: false; title: Tr.s.vid_card; tone: Video.known && Video.card === "" ? Theme.warn : Theme.accent
                        text: !Video.known ? Tr.s.vid_wait : (Video.card !== "" ? Tr.f("vid_card_good", { name: Video.card }) : Tr.s.vid_card_none) }
                }
            }
        }
        Column {
            width: parent.width - left.width - tab.gap
            spacing: tab.gap
            Card {
                width: parent.width
                height: help.implicitHeight + padding * 2
                Column {
                    id: help
                    anchors { left: parent.left; right: parent.right }
                    spacing: 13
                    Label { width: parent.width; text: Tr.s.vid_help; strong: true; font.pixelSize: 15 }
                    Repeater {
                        model: [Tr.f("vid_help_1", { key: Settings.hotkeyFilm || "–" }), Tr.s.vid_help_2, Tr.f("vid_help_3", { key: Settings.hotkeyFilmKeep || "–" }), Tr.s.vid_help_4]
                        Item {
                            id: step
                            required property string modelData
                            required property int index
                            width: help.width
                            height: Math.max(24, line.implicitHeight)
                            Rectangle {
                                id: ball
                                anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                                width: 24; height: 24; radius: 12
                                color: Theme.alpha(Theme.accent, 0.13); border.width: 1; border.color: Theme.alpha(Theme.accent, 0.45)
                                Heading { anchors.centerIn: parent; text: step.index + 1; font.pixelSize: 12; color: Theme.accent }
                            }
                            Label { id: line; anchors { left: ball.right; leftMargin: 12; right: parent.right; verticalCenter: parent.verticalCenter } text: step.modelData; font.pixelSize: 13; lineHeight: 1.18; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                        }
                    }
                }
            }
            Card {
                width: parent.width
                height: dark.implicitHeight + padding * 2
                tone: Theme.warn
                Column {
                    id: dark
                    anchors { left: parent.left; right: parent.right }
                    spacing: 11
                    Row {
                        width: parent.width
                        spacing: 10
                        Icon { anchors.verticalCenter: parent.verticalCenter; name: "video-off"; size: 18; color: Theme.warn }
                        Label { text: Tr.s.vid_black; strong: true; font.pixelSize: 15 }
                    }
                    Label { width: parent.width; text: Tr.s.vid_black_text; color: Theme.dim; font.pixelSize: 13; lineHeight: 1.18; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                    Label { visible: Tweaks.oldScreen; width: parent.width; text: Tr.s.vid_black_windows; font.pixelSize: 13; lineHeight: 1.18; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                    NeonButton { visible: Tweaks.oldScreen; compact: true; icon: "wrench"; tone: Theme.warn; text: Tr.s.vid_black_fix; onClicked: App.open("tweaks", "repair") }
                }
            }
        }
    }
}
