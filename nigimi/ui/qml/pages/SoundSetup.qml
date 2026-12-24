import QtQuick
import "../components"

// Настройка саундпада: устройства, рация, клавиши и короткая инструкция.
Scroller {
    id: tab
    readonly property int gap: Theme.gap
    anchors { fill: parent; leftMargin: -20; rightMargin: -20; topMargin: -12 }
    pad: 20
    spacing: tab.gap

    SoundStart { visible: Mic.state === "new"; width: parent.width }

    Row {
        width: parent.width
        spacing: tab.gap
        Column {
            id: left
            z: 1  // подсказка у поля с клавишами ложится поверх соседней колонки
            width: Math.round((parent.width - tab.gap) * 0.54)
            spacing: tab.gap
            Card {
                visible: Mic.state !== "new"
                width: parent.width
                height: wires.implicitHeight + 24
                padding: 12
                z: 3
                Column {
                    id: wires
                    anchors { left: parent.left; right: parent.right; leftMargin: 6; rightMargin: 6 }
                    OptionRow { icon: "mic"; z: 2; title: Tr.s.snd_mic; text: Mic.lost ? Tr.s.snd_unplugged : Tr.s.snd_mic_text; tone: Mic.lost ? Theme.warn : Theme.accent
                        SoundDevice { width: 236; list: Mic.mics; value: Mic.mic; enabled: Mic.busy === ""; onPicked: (key) => Mic.setMic(key) } }
                    OptionRow { icon: "headphones"; z: 1; title: Tr.s.snd_phones; text: Tr.s.snd_phones_text
                        SoundDevice { width: 236; list: Mic.phonesList; value: Mic.phones; onPicked: (key) => Mic.setPhones(key) } }
                    OptionRow { icon: "audio-lines"; title: Tr.s.snd_level; text: Mic.state === "on" ? Tr.s.snd_level_text : Tr.s.snd_level_off; lit: Mic.state === "on"; divider: false
                        Meter { width: 236; height: 8; pace: 90; tone: Theme.ok; value: Math.min(1, Math.sqrt(Mic.level) * 1.1) } }
                }
            }
            Card {
                visible: Mic.state !== "new"
                width: parent.width
                height: throat.implicitHeight + 24
                padding: 12
                Column {
                    id: throat
                    anchors { left: parent.left; right: parent.right; leftMargin: 6; rightMargin: 6 }
                    OptionRow { icon: "wind"; title: Tr.s.snd_clean; text: Tr.s.snd_clean_text
                        NeonSwitch { checked: Mic.clean; label: Tr.s.snd_clean; onToggled: (v) => Mic.setClean(v) } }
                    OptionRow { icon: "mic-vocal"; title: Tr.s.snd_hush; text: Tr.s.snd_hush_text
                        NeonSwitch { checked: Mic.quieter; label: Tr.s.snd_hush; onToggled: (v) => Mic.setHush(v) } }
                    OptionRow { icon: "mic"; title: Tr.s.snd_voice; text: Tr.s.snd_voice_text; divider: false
                        Row {
                            spacing: 8
                            NeonSlider { width: 170; from: 0; to: 2; value: Mic.voice; tone: Mic.voice > 1 ? Theme.warn : Theme.accent; Accessible.name: Tr.s.snd_voice; onMoved: Mic.setVoice(value) }
                            Label { width: 42; anchors.verticalCenter: parent.verticalCenter; horizontalAlignment: Text.AlignRight; text: Fmt.percent(Mic.voice * 100); font.pixelSize: 12; strong: true }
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
                    OptionRow { icon: "keyboard"; title: Tr.s.snd_talk; text: Tr.s.snd_talk_text
                        KeyField { width: 120; refusal: ""; value: Sounds.talk; read: (event) => Sounds.talkName(event.nativeScanCode); onPicked: (v) => Sounds.setTalk(v) } }
                    OptionRow { icon: "volume-2"; title: Tr.s.snd_even; text: Tr.s.snd_even_text; divider: false
                        NeonSwitch { checked: Sounds.even; label: Tr.s.snd_even; onToggled: (v) => Sounds.setEven(v) } }
                }
            }
            Card {
                width: parent.width
                height: hot.implicitHeight + 24
                padding: 12
                Column {
                    id: hot
                    anchors { left: parent.left; right: parent.right; leftMargin: 6; rightMargin: 6 }
                    Repeater {
                        model: [{ key: "sound_menu", icon: "list-music" }, { key: "sound_stop", icon: "square" }, { key: "sound_up", icon: "volume-2" }, { key: "sound_down", icon: "volume-1" }]
                        OptionRow {
                            id: one
                            required property var modelData
                            required property int index
                            readonly property string wrong: App.keyErrors[modelData.key] || ""
                            readonly property var held: ({ sound_menu: Settings.hotkeySoundMenu, sound_stop: Settings.hotkeySoundStop, sound_up: Settings.hotkeySoundUp, sound_down: Settings.hotkeySoundDown })
                            icon: modelData.icon
                            title: Tr.s["key_" + modelData.key]
                            text: wrong !== "" ? wrong : (Tr.s["key_" + modelData.key + "_text"] || "")
                            tone: wrong !== "" ? Theme.mute : Theme.accent
                            divider: index < 3
                            KeyField { value: one.held[one.modelData.key]; error: one.wrong; onPicked: (v) => Settings.set("hotkey_" + one.modelData.key, v) }
                        }
                    }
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
                    Label { width: parent.width; text: Tr.s.snd_help; strong: true; font.pixelSize: 15 }
                    Repeater {
                        model: [Tr.s.snd_help_1, Tr.f("snd_help_2", { key: Settings.hotkeySoundMenu || "–" }), Tr.s.snd_help_3, Tr.s.snd_help_4, Tr.s.snd_help_5]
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
                height: care.implicitHeight + padding * 2
                tone: Theme.warn
                Column {
                    id: care
                    anchors { left: parent.left; right: parent.right }
                    spacing: 11
                    Row {
                        width: parent.width
                        spacing: 10
                        Icon { anchors.verticalCenter: parent.verticalCenter; name: "triangle-alert"; size: 18; color: Theme.warn }
                        Label { text: Tr.s.snd_care; strong: true; font.pixelSize: 15 }
                    }
                    Repeater {
                        model: [Tr.s.snd_care_rp, Tr.s.snd_care_ac].concat(Mic.wireless ? [Tr.s.snd_care_bt] : [])
                        Label { required property string modelData; width: care.width; text: modelData; color: Theme.dim; font.pixelSize: 13; lineHeight: 1.18; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                    }
                }
            }
            Card {
                visible: Sounds.folders.length > 0
                width: parent.width
                height: shelves.implicitHeight + padding * 2
                Column {
                    id: shelves
                    anchors { left: parent.left; right: parent.right }
                    spacing: 6
                    Label { width: parent.width; text: Tr.s.snd_folders; strong: true; font.pixelSize: 15 }
                    Repeater {
                        model: Sounds.folders
                        Item {
                            id: folder
                            required property string modelData
                            width: shelves.width
                            height: 34
                            Icon { id: pic; anchors { left: parent.left; verticalCenter: parent.verticalCenter } name: "folder"; size: 17; color: Theme.dim }
                            Label { anchors { left: pic.right; leftMargin: 10; right: drop.left; rightMargin: 8; verticalCenter: parent.verticalCenter } text: folder.modelData; elide: Text.ElideMiddle; font.pixelSize: 13 }
                            TitleButton { id: drop; anchors { right: parent.right; verticalCenter: parent.verticalCenter } icon: "x"; tip: Tr.s.snd_folder_drop; onClicked: Sounds.dropFolder(folder.modelData) }
                        }
                    }
                }
            }
            Row {
                visible: Mic.state === "on" || Mic.state === "off"
                spacing: 6
                NeonButton {
                    compact: true; kind: "quiet"; icon: "trash-2"; busy: Mic.busy === "remove"; text: Tr.s.snd_remove
                    onClicked: win.confirm({ title: Tr.s.snd_remove_ask, text: Tr.s.snd_remove_text, accept: Tr.s.do_it, danger: true, onAccept: () => Mic.remove() })
                }
                NeonButton { compact: true; kind: "quiet"; icon: "external-link"; text: "VB-CABLE"; onClicked: App.openUrl("https://www.vb-cable.com") }
            }
        }
    }
}
