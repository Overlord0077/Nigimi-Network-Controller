import QtQuick
import "../components"

// Настройки самой Windows. Каждая показывает настоящее состояние и возвращается одним щелчком.
Item {
    id: page
    // чинить уже нечего, а вкладка с починкой ещё открыта: показываем всё
    readonly property string group: App.tweaksTab === "repair" && !Tweaks.hasRepairs ? "all" : App.tweaksTab
    // у каждого раздела свой цвет: и на кнопке раздела, и на его карточках
    readonly property var tones: ({ "games": Theme.accent, "input": Theme.accent2, "background": Theme.spark, "quiet": Theme.spark2, "look": Theme.accentLow, "repair": Theme.warn })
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
            model: ["all", "repair", "games", "input", "background", "quiet", "look"]
            Chip {
                required property string modelData
                readonly property bool repair: modelData === "repair"
                visible: !repair || Tweaks.hasRepairs
                selectable: true
                selected: page.group === modelData
                tone: page.tones[modelData] || Theme.accent
                icon: repair ? "wrench" : ""
                text: Tr.s["group_" + modelData]
                onClicked: App.tweaksTab = modelData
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
                    required property string note
                    readonly property bool on: mode === "on"
                    visible: page.group === "all" || page.group === group
                    width: (grid.width - grid.columnSpacing) / 2
                    height: 136
                    padding: 15
                    hoverable: true
                    active: on
                    tone: page.tones[group] || Theme.accent
                    tone2: Theme.mix(tone, Theme.bg, 0.45)
                    glow: 0
                    IconBox { id: box; anchors.left: parent.left; icon: card.icon; tone: card.tone; lit: card.on || card.hovered; size: 40 }
                    Label {
                        id: name
                        anchors { left: box.right; leftMargin: 14; right: toggle.left; rightMargin: 12; top: parent.top; topMargin: 1 }
                        text: Tr.s["tw_" + card.key]
                        font.weight: Font.DemiBold
                        font.pixelSize: 15
                    }
                    Label {
                        anchors { left: name.left; right: toggle.left; rightMargin: 12; top: name.bottom; topMargin: 4 }
                        text: Tr.s["tw_" + card.key + "_text"] + (card.note ? ". " + card.note : "")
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
                        tone: card.tone
                        label: name.text
                        onToggled: (v) => Tweaks.set(card.key, v)
                    }
                    Row {
                        anchors { left: name.left; bottom: parent.bottom; bottomMargin: -2 }
                        spacing: 6
                        Chip { visible: card.recommended && !card.on; tone: card.tone; icon: "sparkles"; text: Tr.s.tweak_good }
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
