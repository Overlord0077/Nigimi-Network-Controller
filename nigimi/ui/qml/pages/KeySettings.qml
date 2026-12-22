import QtQuick
import "../components"

// Горячие клавиши: работают поверх игр, даже когда окна не видно.
Item {
    id: tab
    Card {
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: list.implicitHeight + 24
        padding: 12
        Column {
            id: list
            anchors { left: parent.left; right: parent.right; leftMargin: 6; rightMargin: 6 }
            Repeater {
                model: [
                    { key: "show", option: "hotkey_show", icon: "keyboard" },
                    { key: "game", option: "hotkey_game", icon: "swords" },
                    { key: "strip", option: "hotkey_strip", icon: "move" },
                    { key: "lag", option: "hotkey_lag", icon: "activity" },
                    { key: "free", option: "hotkey_free", icon: "shield-off" }
                ]
                OptionRow {
                    id: row
                    required property var modelData
                    required property int index
                    readonly property string wrong: App.keyErrors[modelData.key] || ""
                    readonly property var held: ({ show: Settings.hotkeyShow, game: Settings.hotkeyGame, strip: Settings.hotkeyStrip, lag: Settings.hotkeyLag, free: Settings.hotkeyFree })
                    icon: modelData.icon
                    title: Tr.s["key_" + modelData.key]
                    text: wrong !== "" ? wrong : (Tr.s["key_" + modelData.key + "_text"] || "")
                    tone: wrong !== "" ? Theme.mute : Theme.accent
                    divider: index < 4
                    KeyField { value: row.held[row.modelData.key]; error: row.wrong; onPicked: (v) => Settings.set(row.modelData.option, v) }
                }
            }
        }
    }
}
