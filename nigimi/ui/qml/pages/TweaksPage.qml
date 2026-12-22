import QtQuick
import "../components"

// Настройки самой Windows. Каждая показывает настоящее состояние и возвращается одним щелчком.
Item {
    id: page
    property string group: "all"
    Component.onCompleted: Tweaks.refresh()

    PageHead {
        id: head
        title: Tr.s.nav_tweaks
        text: Tr.s.tweaks_text
        NeonButton {
            kind: Tweaks.todoCount > 0 ? "solid" : "outline"
            icon: "sparkles"
            enabled: Tweaks.loaded
            text: Tweaks.todoCount > 0 ? Tr.f("tweaks_apply", { n: Tweaks.todoCount }) : Tr.s.tweaks_applied
            onClicked: Tweaks.applyRecommended()
        }
    }
    Row {
        id: filter
        anchors.left: parent.left
        y: head.height + 12
        spacing: 8
        Repeater {
            model: ["all", "games", "input", "background", "quiet", "look"]
            Chip {
                required property string modelData
                selectable: true
                selected: page.group === modelData
                text: Tr.s["group_" + modelData]
                onClicked: page.group = modelData
            }
        }
    }
    Scroller {
        anchors { left: parent.left; right: parent.right; top: filter.bottom; topMargin: 8; bottom: parent.bottom; leftMargin: -20; rightMargin: -20 }
        pad: 20
        Grid {
            id: grid
            width: parent.width
            columns: 2
            columnSpacing: 14
            rowSpacing: 14
            Repeater {
                model: Tweaks.items
                Card {
                    id: card
                    required property string key
                    required property string group
                    required property string icon
                    required property string mode
                    required property bool busy
                    required property bool recommended
                    required property bool reboot
                    required property bool relogin
                    required property bool ours
                    readonly property bool on: mode === "on"
                    visible: page.group === "all" || page.group === group
                    width: (grid.width - grid.columnSpacing) / 2
                    height: 136
                    padding: 15
                    hoverable: true
                    active: on
                    glow: 0
                    IconBox { id: box; anchors.left: parent.left; icon: card.icon; lit: card.on; size: 40 }
                    Label {
                        id: name
                        anchors { left: box.right; leftMargin: 14; right: toggle.left; rightMargin: 12; top: parent.top; topMargin: 1 }
                        text: Tr.s["tw_" + card.key]
                        font.weight: Font.DemiBold
                        font.pixelSize: 15
                    }
                    Label {
                        anchors { left: name.left; right: toggle.left; rightMargin: 12; top: name.bottom; topMargin: 4 }
                        text: Tr.s["tw_" + card.key + "_text"]
                        color: Theme.dim
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                        maximumLineCount: 3
                        lineHeight: 1.1
                    }
                    NeonSwitch {
                        id: toggle
                        anchors { right: parent.right; top: parent.top; topMargin: 4 }
                        checked: card.on
                        busy: card.busy
                        label: name.text
                        onToggled: (v) => Tweaks.set(card.key, v)
                    }
                    Row {
                        anchors { left: name.left; bottom: parent.bottom; bottomMargin: -2 }
                        spacing: 6
                        Chip { visible: card.recommended && !card.on; tone: Theme.accent; icon: "sparkles"; text: Tr.s.tweak_good }
                        Chip { visible: card.mode === "mixed"; tone: Theme.warn; text: Tr.s.tweak_mixed }
                        Chip { visible: card.reboot; tone: Theme.warn; icon: "power"; text: Tr.s.tweak_reboot }
                        Chip { visible: card.relogin; tone: Theme.dim; icon: "users"; text: Tr.s.tweak_relogin }
                        Chip { visible: card.ours; tone: Theme.ok; icon: "undo-2"; text: Tr.s.tweak_ours }
                    }
                }
            }
        }
    }
    Empty { anchors.centerIn: parent; visible: !Tweaks.loaded; icon: "loader-circle"; spin: true; text: Tr.s.tweaks_loading }
}
