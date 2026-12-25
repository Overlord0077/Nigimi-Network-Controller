import QtQuick
import "../components"

// DNS: замер, кто отвечает быстрее именно здесь, и смена в один клик.
Item {
    id: page
    Component.onCompleted: Dns.refresh()

    PageHead {
        id: head
        title: Tr.s.nav_network
        text: Tr.s.dns_text
        tabs: [{ key: "programs", icon: "list-checks", text: Tr.s.net_tab_programs }, { key: "link", icon: "route", text: Tr.s.net_tab_link }, { key: "dns", icon: "waypoints", text: "DNS" }]
        tab: App.networkTab
        onPicked: (key) => App.networkTab = key
        Label { visible: Dns.canSecure; anchors.verticalCenter: parent.verticalCenter; text: Tr.s.dns_secure; color: Theme.dim; font.pixelSize: 13 }
        NeonSwitch {
            visible: Dns.canSecure
            anchors.verticalCenter: parent.verticalCenter
            checked: Dns.secure
            enabled: Dns.busy === ""
            label: Tr.s.dns_secure
            onToggled: (v) => Dns.setSecure(v)
            HoverHandler { id: over }
            Tip { text: Tr.s.dns_secure_text; shown: over.hovered; below: true }
        }
        NeonButton { kind: "solid"; icon: "gauge"; busy: Dns.busy === "measure"; enabled: Dns.busy === ""; text: Dns.busy === "measure" ? Tr.s.dns_measuring : Tr.s.dns_measure; onClicked: Dns.measure() }
    }
    Notice {
        id: say
        anchors { left: parent.left; right: parent.right; top: head.bottom; topMargin: visible ? 12 : 0 }
        kind: Dns.noteKind
        text: Dns.note
        busy: Dns.busy !== ""
    }
    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: say.bottom; topMargin: 6; bottom: foot.top; bottomMargin: 8; leftMargin: -12; rightMargin: -14 }
        leftMargin: 12; rightMargin: 14; topMargin: 8; bottomMargin: 8
        clip: true
        spacing: 10
        boundsBehavior: Flickable.StopAtBounds
        model: Dns.servers
        delegate: Card {
            id: row
            required property string key
            required property string name
            required property string address
            required property real ms
            required property real loss
            required property bool secure
            required property bool measured
            required property bool current
            required property bool best
            width: ListView.view.width - 26
            height: 59
            padding: 0
            radius: 14
            active: current
            glow: 0
            hoverable: true
            IconBox { id: box; anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter } size: 34; icon: ({ auto: "router", custom: "pin", adguard: "shield", quad9: "shield-check", yandex: "globe", google: "search", cloudflare: "zap", opendns: "server" })[row.key] || "server"; lit: row.current || row.best; tone: row.best ? Theme.ok : Theme.accent }
            Column {
                anchors { left: box.right; leftMargin: 14; verticalCenter: parent.verticalCenter }
                width: 268
                spacing: 1
                Row {
                    width: parent.width
                    spacing: 8
                    Label { text: row.name; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
                    Label { text: row.address; font.pixelSize: 12; color: Theme.faint; anchors.verticalCenter: parent.verticalCenter; visible: row.key !== "auto" && row.key !== "custom" }
                }
                Label { width: parent.width; text: row.key === "custom" ? row.address : Tr.s["dns_" + row.key + "_text"]; font.pixelSize: 12; color: Theme.dim }
            }
            Item {
                id: meter
                anchors { left: parent.left; leftMargin: 366; right: tags.left; rightMargin: 16; verticalCenter: parent.verticalCenter }
                height: 20
                visible: row.measured
                Meter {
                    anchors { left: parent.left; right: safe.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
                    value: row.ms < 0 ? 0 : row.ms / 120
                    tone: row.ms < 40 ? Theme.ok : (row.ms < 80 ? Theme.warn : Theme.mute)
                }
                Icon {
                    id: safe
                    anchors { right: value.left; verticalCenter: parent.verticalCenter }
                    width: row.secure ? 15 : 0
                    visible: row.secure
                    name: "lock"
                    size: 15
                    weight: 2
                    color: Theme.ok
                    HoverHandler { id: lockOver }
                    Tip { text: Tr.s.dns_locked; shown: lockOver.hovered }
                }
                Label { id: value; anchors { right: parent.right; verticalCenter: parent.verticalCenter } width: 72; horizontalAlignment: Text.AlignRight; font.family: Theme.display; font.pixelSize: 15; color: row.ms < 0 ? Theme.mute : Theme.text; text: row.ms < 0 ? Tr.s.dns_silent : Fmt.ms(row.ms) + " " + Tr.s.u_ms }
            }
            Row {
                id: tags
                anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                width: 226
                layoutDirection: Qt.RightToLeft
                spacing: 10
                NeonButton { visible: !row.current; compact: true; kind: row.best ? "solid" : "outline"; busy: Dns.busy === row.key; enabled: Dns.busy === ""; text: Tr.s.dns_set; onClicked: Dns.apply(row.key) }
                Chip { anchors.verticalCenter: parent.verticalCenter; visible: row.current; tone: Theme.accent; icon: Dns.locked ? "lock" : "check"; text: Tr.s.dns_current }
                Chip { anchors.verticalCenter: parent.verticalCenter; visible: row.best; tone: Theme.ok; icon: "trending-up"; text: Tr.s.dns_best }
            }
        }
    }
    Item {
        id: foot
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: 42
        Field {
            id: own
            anchors.left: parent.left
            width: 300
            icon: "pin"
            placeholderText: Tr.s.dns_own
            onTextChanged: bad = false
            onAccepted: add.clicked()
        }
        NeonButton {
            id: add
            anchors { left: own.right; leftMargin: 12 }
            icon: "plus"
            enabled: own.text.trim() !== ""
            text: Tr.s.dns_own_add
            onClicked: { if (Dns.setCustom(own.text)) { own.text = ""; own.focus = false } else own.bad = true }
        }
        Label {
            anchors { left: add.right; leftMargin: 20; right: parent.right; verticalCenter: parent.verticalCenter }
            text: own.bad ? Tr.s.dns_own_bad : Tr.s.dns_note
            color: own.bad ? Theme.mute : Theme.faint
            font.pixelSize: 12
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            lineHeight: 1.15
        }
    }
}
