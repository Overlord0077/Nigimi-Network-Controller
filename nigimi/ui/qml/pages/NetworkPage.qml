import QtQuick
import QtQuick.Window
import "../components"

// Программы, которые сейчас ходят в сеть: скорость, глушилка и лимиты.
Item {
    id: page
    property string open: ""
    readonly property bool live: Window.window !== null && Window.window.visible && Window.window.visibility !== Window.Minimized
    onLiveChanged: Net.watch(live)
    Component.onCompleted: Net.watch(live)
    Component.onDestruction: { Net.watch(false); Net.search("") }
    readonly property var presets: [0, 262144, 524288, 1048576, 2097152, 5242880, 10485760]

    PageHead {
        id: head
        title: Tr.s.nav_network
        text: Tr.s.net_text
        tabs: [{ key: "programs", icon: "list-checks", text: Tr.s.net_tab_programs }, { key: "link", icon: "route", text: Tr.s.net_tab_link }, { key: "dns", icon: "waypoints", text: "DNS" }]
        tab: App.networkTab
        onPicked: (key) => App.networkTab = key
        NeonButton { icon: "plus"; text: Tr.s.net_add; onClicked: { var path = App.pickProgram("net"); if (path !== "") page.open = path } }
        NeonButton { icon: "shield-off"; tone: Theme.mute; enabled: Net.ruleCount > 0; busy: Net.busy; text: Tr.s.net_free_all; onClicked: Net.clearAll() }
    }

    Item {
        id: tools
        y: head.height + 12
        width: parent.width
        height: 42
        Field { id: query; anchors.left: parent.left; width: 320; icon: "search"; placeholderText: Tr.s.net_search; onTextChanged: Net.search(text) }
        Row {
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            spacing: 10
            Chip { anchors.verticalCenter: parent.verticalCenter; visible: Net.driver; tone: Theme.limit; icon: "gauge"; text: Tr.s.net_driver }
            Chip { anchors.verticalCenter: parent.verticalCenter; tone: Theme.accent; icon: "arrow-down"; text: Fmt.speed(Stats.down) }
            Chip { anchors.verticalCenter: parent.verticalCenter; tone: Theme.accent2; icon: "arrow-up"; text: Fmt.speed(Stats.up) }
        }
    }

    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: tools.bottom; topMargin: 10; bottom: parent.bottom }
        anchors.leftMargin: -12
        anchors.rightMargin: -14
        leftMargin: 12
        rightMargin: 14
        topMargin: 6
        bottomMargin: 10
        clip: true
        model: Net.programs
        spacing: 10
        boundsBehavior: Flickable.StopAtBounds
        cacheBuffer: 400
        move: Transition { NumberAnimation { property: "y"; duration: 260; easing.type: Easing.OutCubic } }
        moveDisplaced: Transition { NumberAnimation { property: "y"; duration: 260; easing.type: Easing.OutCubic } }

        delegate: Item {
            id: row
            required property string path
            required property string name
            required property string exe
            required property real down
            required property real up
            required property int links
            required property bool mute
            required property int limitDown
            required property int limitUp
            required property bool locked
            required property string error
            required property bool inGame
            readonly property bool limited: limitDown > 0 || limitUp > 0
            readonly property bool opened: page.open === path && !locked
            readonly property color tone: mute ? Theme.mute : (limited ? Theme.limit : Theme.accent)
            width: ListView.view.width - 26
            height: 62 + (opened ? drawer.implicitHeight + 14 : 0)
            Behavior on height { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

            Card {
                anchors.fill: parent
                padding: 0
                radius: 14
                hoverable: !row.locked
                active: row.mute || row.limited
                glow: 0
                tone: row.tone
                tone2: row.tone
            }
            Item {
                width: parent.width
                height: 62
                MouseArea { anchors.fill: parent; enabled: !row.locked; cursorShape: row.locked ? Qt.ArrowCursor : Qt.PointingHandCursor; onClicked: page.open = row.opened ? "" : row.path }
                AppIcon { id: pic; size: 32; path: row.path; anchors { left: parent.left; leftMargin: 16; verticalCenter: parent.verticalCenter } opacity: row.mute ? 0.55 : 1 }
                Column {
                    anchors { left: pic.right; leftMargin: 14; right: state.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
                    spacing: 2
                    Label { width: parent.width; text: row.name; font.weight: Font.DemiBold }
                    Label { width: parent.width; font.pixelSize: 12; color: row.error !== "" ? Theme.mute : Theme.dim; text: row.error !== "" ? row.error : (row.exe + (row.links > 0 ? "  ·  " + Tr.f("net_links", { n: row.links }) : "")) }
                }
                Row {
                    id: state
                    anchors { right: speeds.left; rightMargin: 16; verticalCenter: parent.verticalCenter }
                    spacing: 6
                    Chip { visible: row.inGame; tone: Theme.ok; icon: "swords"; text: Tr.s.net_by_game }
                    Chip { visible: row.mute; tone: Theme.mute; icon: "wifi-off"; text: Tr.s.muted }
                    Chip { visible: !row.mute && row.limitDown > 0; tone: Theme.limit; text: "↓ " + Fmt.limit(row.limitDown) }
                    Chip { visible: !row.mute && row.limitUp > 0; tone: Theme.limit; text: "↑ " + Fmt.limit(row.limitUp) }
                    Chip { visible: row.locked; tone: Theme.dim; icon: "lock"; text: Tr.s.net_system }
                }
                Row {
                    id: speeds
                    anchors { right: acts.left; rightMargin: 14; verticalCenter: parent.verticalCenter }
                    spacing: 4
                    Repeater {
                        model: [{ v: row.down, i: "arrow-down", c: Theme.accent }, { v: row.up, i: "arrow-up", c: Theme.accent2 }]
                        Item {
                            required property var modelData
                            width: 96
                            height: 24
                            opacity: modelData.v > 0 ? 1 : 0.38
                            Label { id: num; anchors { right: parent.right; verticalCenter: parent.verticalCenter } text: Fmt.speed(modelData.v); font.pixelSize: 13; font.weight: Font.Medium }
                            Icon { anchors { right: num.left; rightMargin: 5; verticalCenter: parent.verticalCenter } name: modelData.i; size: 13; weight: 2.4; color: modelData.c }
                        }
                    }
                }
                Row {
                    id: acts
                    anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                    width: 84
                    spacing: 8
                    NeonButton {
                        visible: !row.locked
                        width: 38; compact: true
                        icon: row.mute ? "wifi-off" : "wifi"
                        kind: row.mute ? "solid" : "outline"
                        tone: row.mute ? Theme.mute : Theme.accent
                        Accessible.name: row.mute ? Tr.s.net_unmute : Tr.s.net_mute
                        onClicked: Net.setMute(row.path, !row.mute)
                        Tip { text: row.mute ? Tr.s.net_unmute : Tr.s.net_mute; shown: parent.hovered }
                    }
                    NeonButton {
                        visible: !row.locked
                        width: 38; compact: true
                        icon: "gauge"
                        kind: row.limited ? "solid" : "outline"
                        tone: Theme.limit
                        Accessible.name: Tr.s.net_limit
                        onClicked: page.open = row.opened ? "" : row.path
                        Tip { text: Tr.s.net_limit; shown: parent.hovered }
                    }
                }
            }

            Column {
                id: drawer
                visible: opacity > 0
                opacity: row.opened ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: 180 } }
                anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: 64; leftMargin: 16; rightMargin: 16 }
                spacing: 10
                Repeater {
                    model: [{ way: "down", icon: "arrow-down", title: Tr.s.down }, { way: "up", icon: "arrow-up", title: Tr.s.up }]
                    Row {
                        id: line
                        width: parent.width
                        required property var modelData
                        readonly property bool isDown: modelData.way === "down"
                        readonly property int now: isDown ? row.limitDown : row.limitUp
                        function put(bytes) { Net.setLimit(row.path, isDown ? bytes : row.limitDown, isDown ? row.limitUp : bytes) }
                        spacing: 7
                        Row {
                            width: 96
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 7
                            Icon { anchors.verticalCenter: parent.verticalCenter; name: line.modelData.icon; size: 15; weight: 2.2; color: Theme.limit }
                            Label { text: line.modelData.title; font.pixelSize: 13; color: Theme.dim }
                        }
                        Repeater {
                            model: page.presets
                            Chip {
                                required property int modelData
                                anchors.verticalCenter: parent.verticalCenter
                                selectable: true
                                selected: line.now === modelData
                                text: modelData === 0 ? Tr.s.net_no_limit : Fmt.limit(modelData)
                                onClicked: line.put(modelData)
                            }
                        }
                        Field {
                            id: own
                            anchors.verticalCenter: parent.verticalCenter
                            width: 112
                            implicitHeight: 32
                            font.pixelSize: 13
                            placeholderText: Tr.s.net_own
                            readonly property bool custom: line.now > 0 && page.presets.indexOf(line.now) < 0
                            text: custom ? String(Math.round(line.now / 1024)) : ""
                            validator: IntValidator { bottom: 8; top: 9999999 }
                            onAccepted: { line.put(parseInt(text) * 1024); focus = false }
                            Tip { text: Tr.s.net_own_tip; shown: own.hovered && !own.activeFocus }
                        }
                    }
                }
            }
        }
    }
    Empty {
        visible: list.count === 0
        anchors { horizontalCenter: list.horizontalCenter; verticalCenter: list.verticalCenter }
        icon: query.text !== "" ? "search" : "loader-circle"
        spin: query.text === ""
        title: query.text !== "" ? Tr.s.net_not_found : Tr.s.net_listen
        text: query.text !== "" ? Tr.s.net_not_found_text : Tr.s.net_listen_text
    }
}
