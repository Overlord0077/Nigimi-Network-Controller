import QtQuick
import "../components"

Item {
    id: page
    readonly property int gap: Theme.gap
    PageHead { id: head; title: Tr.s.nav_settings; text: Tr.s.set_text }
    Scroller {
        id: scroll
        anchors { left: parent.left; right: parent.right; top: head.bottom; topMargin: -4; bottom: parent.bottom; leftMargin: -20; rightMargin: -20 }
        pad: 20
        spacing: page.gap

        Item {
            width: parent.width
            height: 104
            Row {
                id: themes
                anchors.left: parent.left
                spacing: 12
                readonly property real cell: (parent.width - spacing * 4) / 5
                Repeater {
                    model: ["arcane", "tomb", "sakura", "emerald", "crimson"]
                    ThemeCard {
                        required property string modelData
                        width: themes.cell
                        key: modelData
                        title: Tr.s["theme_" + modelData]
                        selected: Theme.name === modelData
                        onClicked: Settings.set("theme", modelData)
                    }
                }
            }
        }
        Row {
            width: parent.width
            spacing: page.gap
            Column {
                id: one
                width: (parent.width - page.gap) / 2
                spacing: page.gap
                Card {
                    width: parent.width
                    height: startList.implicitHeight + 24
                    padding: 12
                    Column {
                        id: startList
                        anchors { left: parent.left; right: parent.right; leftMargin: 6; rightMargin: 6 }
                        OptionRow { icon: "rocket"; title: Tr.s.set_autostart; text: Tr.s.set_autostart_text
                            NeonSwitch { checked: Settings.autostart; busy: App.autostartBusy; label: Tr.s.set_autostart; onToggled: (v) => App.setAutostart(v) } }
                        OptionRow { icon: "app-window"; title: Tr.s.set_hidden; text: Tr.s.set_hidden_text
                            NeonSwitch { checked: Settings.startHidden; label: Tr.s.set_hidden; onToggled: (v) => Settings.set("start_hidden", v) } }
                        OptionRow { icon: "eye-off"; tone: Settings.stealth ? Theme.ok : Theme.accent; title: Tr.s.set_stealth
                            text: Settings.stealth ? (Settings.hotkeyShow !== "" ? Tr.f("set_stealth_on", { key: Settings.hotkeyShow }) : Tr.s.set_stealth_nokey) : Tr.s.set_stealth_text
                            NeonSwitch { checked: Settings.stealth; tone: Theme.ok; label: Tr.s.set_stealth; onToggled: (v) => Settings.set("stealth", v) } }
                        OptionRow { icon: "network"; title: Tr.s.set_keep; text: Tr.s.set_keep_text; divider: false
                            NeonSwitch { checked: Settings.keepRules; label: Tr.s.set_keep; onToggled: (v) => Settings.set("keep_rules", v) } }
                    }
                }
                Card {
                    width: parent.width
                    height: aboutList.implicitHeight + 24
                    padding: 12
                    Column {
                        id: aboutList
                        anchors { left: parent.left; right: parent.right; leftMargin: 6; rightMargin: 6 }
                        OptionRow { icon: "download"; title: Tr.s.set_updates; text: App.updateVersion !== "" ? Tr.f("update_chip", { v: App.updateVersion }) : Tr.f("set_version", { v: App.version })
                            NeonButton { compact: true; kind: App.updateVersion !== "" ? "solid" : "quiet"; text: App.updateVersion !== "" ? Tr.s.set_get : Tr.s.set_check; onClicked: App.updateVersion !== "" ? App.openUpdate() : App.checkUpdate(true) }
                            NeonSwitch { anchors.verticalCenter: parent.verticalCenter; checked: Settings.checkUpdates; label: Tr.s.set_updates; onToggled: (v) => Settings.set("check_updates", v) } }
                        Item {
                            width: parent.width
                            height: 50
                            Row {
                                anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                                spacing: 6
                                NeonButton { compact: true; kind: "quiet"; icon: "external-link"; text: "GitHub"; onClicked: App.openUrl(App.repo) }
                                NeonButton { compact: true; kind: "quiet"; icon: "bug"; text: Tr.s.set_report; onClicked: App.openUrl(App.repo + "/issues/new") }
                                NeonButton { compact: true; kind: "quiet"; icon: "folder-open"; text: Tr.s.set_logs; onClicked: App.openLogs() }
                            }
                        }
                    }
                }
            }
            Column {
                width: one.width
                spacing: page.gap
                Card {
                    width: parent.width
                    height: lookList.implicitHeight + 24
                    padding: 12
                    z: 3
                    Column {
                        id: lookList
                        anchors { left: parent.left; right: parent.right; leftMargin: 6; rightMargin: 6 }
                        OptionRow { icon: "languages"; title: Tr.s.set_language
                            Dropdown {
                                width: 176
                                model: Lang.languages
                                textRole: "text"
                                valueRole: "key"
                                currentIndex: { for (var i = 0; i < Lang.languages.length; i++) if (Lang.languages[i].key === Lang.code) return i; return 0 }
                                onActivated: (i) => Settings.set("language", Lang.languages[i].key)
                            } }
                        OptionRow { icon: "sparkles"; title: Tr.s.set_motion; text: Tr.s.set_motion_text
                            NeonSwitch { checked: Settings.animations; label: Tr.s.set_motion; onToggled: (v) => Settings.set("animations", v) } }
                        OptionRow { icon: "picture-in-picture-2"; title: Tr.s.mini; text: Tr.s.set_mini_text; divider: false
                            NeonSlider { width: 96; anchors.verticalCenter: parent.verticalCenter; visible: Settings.miniVisible; from: 0.35; to: 1; value: Settings.miniOpacity; onMoved: Settings.set("mini_opacity", value) }
                            NeonSwitch { anchors.verticalCenter: parent.verticalCenter; checked: Settings.miniVisible; label: Tr.s.mini; onToggled: App.toggleMini() } }
                    }
                }
                Card {
                    width: parent.width
                    height: keyList.implicitHeight + 24
                    padding: 12
                    Column {
                        id: keyList
                        anchors { left: parent.left; right: parent.right; leftMargin: 6; rightMargin: 6 }
                        OptionRow { icon: "keyboard"; title: Tr.s.key_show; text: App.keyErrors.show || ""
                            KeyField { width: page.width < 900 ? 164 : 190; value: Settings.hotkeyShow; error: App.keyErrors.show || ""; onPicked: (v) => Settings.set("hotkey_show", v) } }
                        OptionRow { icon: "swords"; title: Tr.s.key_game; text: App.keyErrors.game || ""
                            KeyField { width: page.width < 900 ? 164 : 190; value: Settings.hotkeyGame; error: App.keyErrors.game || ""; onPicked: (v) => Settings.set("hotkey_game", v) } }
                        OptionRow { icon: "shield-off"; title: Tr.s.key_free; text: App.keyErrors.free || ""; divider: false
                            KeyField { width: page.width < 900 ? 164 : 190; value: Settings.hotkeyFree; error: App.keyErrors.free || ""; onPicked: (v) => Settings.set("hotkey_free", v) } }
                    }
                }
            }
        }
        Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: Tr.f("set_foot", { v: App.version }); color: Theme.faint; font.pixelSize: 12 }
    }
}
