import QtQuick
import "../components"

// Связь: дорога до сервера игры и ответ, где теряются пакеты.
Item {
    id: page
    readonly property bool running: Link.state === "running"
    readonly property var verdict: Link.verdict
    readonly property color tone: ({ ok: Theme.ok, warn: Theme.warn, bad: Theme.mute })[verdict.tone] || Theme.accent

    PageHead {
        id: head
        title: Tr.s.nav_network
        text: Tr.s.link_text
        tabs: [{ key: "programs", icon: "list-checks", text: Tr.s.net_tab_programs }, { key: "link", icon: "route", text: Tr.s.net_tab_link }, { key: "dns", icon: "waypoints", text: "DNS" }]
        tab: App.networkTab
        onPicked: (key) => App.networkTab = key
        NeonButton { visible: Link.report !== "" && !page.running; kind: "quiet"; icon: "clipboard-copy"; text: Tr.s.link_copy; onClicked: App.copy(Link.report) }
        NeonButton { kind: page.running ? "quiet" : "solid"; icon: page.running ? "x" : "scan-search"; text: page.running ? Tr.s.cancel : Tr.s.link_check; onClicked: page.running ? Link.cancel() : Link.check() }
    }

    // --- сейчас ------------------------------------------------------------------------
    Row {
        id: tiles
        anchors { left: parent.left; right: parent.right; top: head.bottom; topMargin: 8 }
        height: 92
        spacing: Theme.gap
        readonly property real cell: (width - spacing * 3) / 4
        Repeater {
            model: [
                { icon: "router", title: Tr.s.link_router, value: Fmt.ms(Stats.router), unit: Tr.s.u_ms, hot: Stats.router > 15 },
                { icon: Stats.toServer ? "server" : "globe", title: Stats.toServer ? (Link.near ? Tr.s.link_near : Tr.s.link_server) : Tr.s.link_internet, value: Fmt.ms(Stats.ping), unit: Tr.s.u_ms, hot: Stats.ping > 120 },
                { icon: "activity", title: Tr.s.link_jitter, value: Fmt.ms(Stats.jitter), unit: Tr.s.u_ms, hot: Stats.jitter > 15 },
                { icon: "wifi-off", title: Tr.s.link_loss, value: Fmt.ms(Stats.loss), unit: "%", hot: Stats.loss >= 3 }
            ]
            Card {
                id: tile
                required property var modelData
                required property int index
                width: tiles.cell
                height: tiles.height
                padding: 14
                IconBox { id: badge; anchors { left: parent.left; verticalCenter: parent.verticalCenter } icon: tile.modelData.icon; size: 40; tone: tile.modelData.hot ? Theme.mute : Theme.turn(tile.index) }
                Column {
                    anchors { left: badge.right; leftMargin: 12; right: parent.right; verticalCenter: parent.verticalCenter }
                    spacing: 1
                    Label { width: parent.width; text: tile.modelData.title; font.pixelSize: 12; color: Theme.dim }
                    Row {
                        spacing: 5
                        Heading { id: big; text: tile.modelData.value; font.pixelSize: 25; font.weight: Font.Bold; color: tile.modelData.hot ? Theme.mute : Theme.text }
                        Label { anchors.baseline: big.baseline; text: tile.modelData.unit; color: Theme.dim; font.pixelSize: 13 }
                    }
                }
            }
        }
    }

    // --- вывод -------------------------------------------------------------------------
    Card {
        id: answer
        anchors { left: parent.left; right: parent.right; top: tiles.bottom; topMargin: Theme.gap }
        height: 96
        active: page.verdict.title !== undefined || page.running
        tone: page.running ? Theme.accent : page.tone
        tone2: page.running ? Theme.accent2 : page.tone
        IconBox {
            id: sign
            anchors { left: parent.left; verticalCenter: parent.verticalCenter }
            size: 52
            icon: page.running ? "route" : (({ ok: "circle-check", warn: "info", bad: "triangle-alert" })[page.verdict.tone] || "route")
            tone: page.running ? Theme.accent : page.tone
        }
        Column {
            anchors { left: sign.right; leftMargin: 18; right: card.left; rightMargin: 18; verticalCenter: parent.verticalCenter }
            spacing: 5
            Heading { width: parent.width; text: page.running ? Link.text : (page.verdict.title || Tr.s.link_idle); font.pixelSize: 18; elide: Text.ElideRight }
            Label { visible: !page.running; width: parent.width; text: page.verdict.text || Tr.s.link_idle_text; color: Theme.dim; font.pixelSize: 13; wrapMode: Text.WordWrap; maximumLineCount: 2; lineHeight: 1.15 }
            Meter { visible: page.running; width: parent.width; value: Link.progress }
        }
        Row {
            id: card
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            spacing: 8
            visible: !page.running && Link.card.kind !== undefined
            Chip { icon: ({ cable: "cable", wifi: "wifi", vpn: "shield", mobile: "globe" })[Link.card.kind] || "network"; text: (Link.card.title || "") + (Link.card.signal >= 0 ? " " + Link.card.signal + "%" : ""); tone: Link.card.kind === "vpn" || (Link.card.signal >= 0 && Link.card.signal < 55) ? Theme.warn : Theme.accent }
            Chip { visible: Link.card.mbit > 0; icon: "gauge"; text: Tr.f("link_mbit", { n: Link.card.mbit }); tone: Link.card.kind === "cable" && Link.card.mbit <= 100 ? Theme.warn : Theme.dim }
        }
    }

    // --- дорога ------------------------------------------------------------------------
    ListView {
        id: road
        anchors { left: parent.left; right: parent.right; top: answer.bottom; topMargin: 12; bottom: parent.bottom; leftMargin: -12; rightMargin: -14 }
        leftMargin: 12; rightMargin: 14; topMargin: 2; bottomMargin: 8
        clip: true
        spacing: 0
        boundsBehavior: Flickable.StopAtBounds
        model: Link.hops
        delegate: Item {
            id: hop
            required property int index
            required property string who
            required property string address
            required property real ping
            required property real loss
            required property bool bad
            required property bool silent
            readonly property color tint: silent ? Theme.faint : (bad ? Theme.mute : Theme.ok)
            width: ListView.view.width - 26
            height: 36
            Rectangle { visible: hop.index > 0; anchors { left: parent.left; leftMargin: 15 } width: 2; height: parent.height / 2; color: Theme.alpha(hop.tint, 0.45) }
            Rectangle { visible: hop.index < road.count - 1; anchors { left: parent.left; leftMargin: 15 } y: parent.height / 2; width: 2; height: parent.height / 2; color: Theme.alpha(hop.tint, 0.45) }
            NeonRect { anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter } width: 12; height: 12; radius: 6; spread: 6; stroke: 2; colorA: hop.tint; colorB: hop.tint; fillA: Theme.bg; glow: hop.silent ? 0 : 0.6 }
            Label { anchors { left: parent.left; leftMargin: 40; verticalCenter: parent.verticalCenter } width: 190; text: hop.who; font.weight: Font.Medium; color: hop.silent ? Theme.faint : Theme.text }
            Label { anchors { left: parent.left; leftMargin: 236; verticalCenter: parent.verticalCenter } text: hop.address; color: Theme.dim; font.pixelSize: 13 }
            Label { anchors { right: parent.right; rightMargin: 130; verticalCenter: parent.verticalCenter } visible: !hop.silent; text: hop.ping < 0 ? "–" : Fmt.ms(hop.ping) + " " + Tr.s.u_ms; font.family: Theme.display; font.pixelSize: 15 }
            Chip { anchors { right: parent.right; verticalCenter: parent.verticalCenter } visible: !hop.silent; tone: hop.bad ? Theme.mute : Theme.ok; text: hop.bad ? Tr.f("link_lost", { n: Math.round(hop.loss) }) : Tr.s.link_clean }
        }
        Empty { anchors.centerIn: parent; visible: road.count === 0 && !page.running; icon: "route"; text: Tr.s.link_empty }
    }
}
