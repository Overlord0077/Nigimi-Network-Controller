import QtQuick
import "../components"

// Главная: магический круг, железо, сеть и всё, что сейчас ограничено.
Item {
    id: page

    readonly property int gap: Theme.gap
    readonly property real leftW: Math.round((width - gap) * 0.47)
    readonly property real bottomH: Math.max(212, Math.round(height * 0.335))

    Item {
        id: hero
        anchors.left: parent.left
        width: page.leftW
        height: page.height - page.bottomH - page.gap

        ArcaneCore {
            anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 2 }
            width: Math.min(parent.width, parent.height - 60)
            height: width
            active: Game.active
            busy: Game.busy
            stateText: Game.busy ? Tr.s.core_busy : (Game.active ? Tr.s.core_on : Tr.s.core_off)
            caption: Game.active ? (Game.gameName || Tr.s.core_manual) : Tr.s.core_hint
            onTriggered: Game.toggle()
        }
        Row {
            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 2 }
            spacing: 10
            NeonButton {
                compact: true
                kind: "outline"
                icon: "timer"
                text: Tr.s.dash_bench
                onClicked: { App.open("game", "mode") }
            }
            NeonButton {
                compact: true
                kind: "outline"
                tone: Theme.mute
                icon: "shield-off"
                enabled: Net.ruleCount > 0
                text: Tr.s.dash_reset
                onClicked: Net.clearAll()
            }
        }
    }

    Grid {
        id: tiles
        anchors.right: parent.right
        width: page.width - page.leftW - page.gap
        height: hero.height
        columns: 2
        spacing: page.gap
        readonly property real cw: (width - spacing) / 2
        readonly property real ch: (height - spacing) / 2

        StatTile {
            width: tiles.cw; height: tiles.ch
            icon: "cpu"
            toneA: Theme.cpu
            title: Tr.s.cpu
            value: Math.round(Stats.cpu)
            unit: "%"
            level: Stats.cpu / 100
            history: Stats.cpuHistory
            detail: Stats.cpuName
        }
        StatTile {
            width: tiles.cw; height: tiles.ch
            icon: "gpu"
            toneA: Theme.gpu
            title: Tr.s.gpu
            value: Stats.gpu < 0 ? "–" : Math.round(Stats.gpu)
            unit: Stats.gpu < 0 ? "" : "%"
            level: Math.max(0, Stats.gpu) / 100
            history: Stats.gpuHistory
            detail: Stats.gpuName
            extra: Stats.gpuTemp > 0 ? Math.round(Stats.gpuTemp) + "°" : ""
            extraTone: Stats.gpuTemp > 82 ? Theme.mute : (Stats.gpuTemp > 74 ? Theme.warn : Theme.dim)
        }
        StatTile {
            width: tiles.cw; height: tiles.ch
            icon: "memory-stick"
            toneA: Theme.ram
            title: Tr.s.ram
            value: Math.round(Stats.ram)
            unit: "%"
            level: Stats.ram / 100
            history: Stats.ramHistory
            detail: Tr.f("ram_of", { used: Fmt.num(Stats.ramUsed, 1), total: Fmt.num(Stats.ramTotal, 0) })
        }
        StatTile {
            width: tiles.cw; height: tiles.ch
            icon: "activity"
            title: Tr.s.ping
            value: Fmt.ms(Stats.ping)
            unit: Stats.ping < 0 ? "" : Tr.s.u_ms
            level: Stats.ping < 0 ? 0 : Math.min(1, Stats.ping / 150)
            history: Stats.pingHistory
            ceiling: 80
            toneA: Stats.ping < 0 ? Theme.faint : (Stats.ping < 60 ? Theme.ok : (Stats.ping < 120 ? Theme.warn : Theme.mute))
            detail: Tr.f("jitter", { v: Fmt.ms(Stats.jitter) }) + (Stats.loss > 0.4 ? "   " + Tr.f("loss", { v: Fmt.num(Stats.loss, 1) }) : "")
        }
    }

    Card {
        id: net
        anchors.left: parent.left
        y: page.height - page.bottomH
        width: Math.round(page.width * 0.60)
        height: page.bottomH
        padding: 18

        Row {
            id: speeds
            anchors.left: parent.left
            spacing: 34
            Repeater {
                model: [
                    { icon: "arrow-down", title: Tr.s.down, value: Stats.down, tone: Theme.down },
                    { icon: "arrow-up", title: Tr.s.up, value: Stats.up, tone: Theme.up }
                ]
                Row {
                    required property var modelData
                    spacing: 12
                    Rectangle {
                        width: 36; height: 36; radius: 11
                        color: Theme.alpha(modelData.tone, 0.14)
                        border.width: 1
                        border.color: Theme.alpha(modelData.tone, 0.45)
                        Icon { anchors.centerIn: parent; name: modelData.icon; size: 18; weight: 2.2; color: modelData.tone }
                    }
                    Column {
                        spacing: -2
                        Label { text: modelData.title; font.pixelSize: 12; color: Theme.dim }
                        Row {
                            spacing: 5
                            Heading { id: number; text: Fmt.speedPair(modelData.value)[0]; font.pixelSize: 22; font.weight: Font.Bold }
                            Label { anchors.baseline: number.baseline; text: Fmt.speedPair(modelData.value)[1]; font.pixelSize: 12; color: Theme.dim }
                        }
                    }
                }
            }
        }
        NeonChart {
            anchors { left: parent.left; right: parent.right; top: speeds.bottom; topMargin: 12; bottom: parent.bottom; leftMargin: -8; rightMargin: -8; bottomMargin: -8 }
            dual: true
            minTop: 200 * 1024
            valuesB: Stats.upHistory
            valuesA: Stats.downHistory
        }
    }

    Card {
        anchors.right: parent.right
        y: net.y
        width: page.width - net.width - page.gap
        height: page.bottomH
        padding: 18

        Item {
            id: head
            width: parent.width
            height: 26
            Label { anchors { left: parent.left; verticalCenter: parent.verticalCenter } text: Tr.s.dash_rules; strong: true; font.pixelSize: 15 }
            NeonButton {
                anchors { right: parent.right; rightMargin: -8; verticalCenter: parent.verticalCenter }
                kind: "quiet"; compact: true
                icon: "plus"
                text: Tr.s.dash_add
                onClicked: App.open("network", "programs")
            }
        }
        Column {
            anchors { left: parent.left; right: parent.right; top: head.bottom; topMargin: 14 }
            spacing: 10
            Repeater {
                model: Net.rules
                Item {
                    id: rule
                    required property string name
                    required property string path
                    required property bool mute
                    required property int limitDown
                    required property int limitUp
                    required property int index
                    visible: index < 3
                    width: parent.width
                    height: 34
                    AppIcon { id: pic; path: rule.path; anchors { left: parent.left; verticalCenter: parent.verticalCenter } }
                    Label { anchors { left: pic.right; leftMargin: 12; right: tag.left; rightMargin: 8; verticalCenter: parent.verticalCenter } text: rule.name; font.weight: Font.Medium }
                    Chip {
                        id: tag
                        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                        icon: rule.mute ? "wifi-off" : "gauge"
                        tone: rule.mute ? Theme.mute : Theme.limit
                        text: rule.mute ? Tr.s.muted : (rule.limitDown ? "↓ " + Fmt.speed(rule.limitDown) : "↑ " + Fmt.speed(rule.limitUp))
                    }
                }
            }
        }
        Column {
            anchors { centerIn: parent; verticalCenterOffset: 14 }
            width: parent.width - 30
            spacing: 10
            visible: Net.ruleCount === 0
            Icon { anchors.horizontalCenter: parent.horizontalCenter; name: "infinity"; size: 30; color: Theme.faint }
            Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: Tr.s.dash_free; color: Theme.dim; wrapMode: Text.WordWrap; font.pixelSize: 13; lineHeight: 1.2 }
        }
    }
}
