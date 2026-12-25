import QtQuick
import "../components"

// Профили игр: готовые уровни графики, что в ней съедает кадры, и кнопка, которая всё это ставит.
Item {
    id: page
    readonly property int gap: Theme.gap
    readonly property var card: Profiles.card
    readonly property bool leveled: Profiles.levels.length > 0
    // что настройка грузит: видеокарту, процессор с памятью или всё сразу. Цвета те же, что у плиток на главной
    readonly property var loads: ({ "card": Theme.gpu, "mind": Theme.ram, "both": Theme.cpu })
    Component.onCompleted: Profiles.refresh()
    // игру закрыли или открыли, пока страница на экране
    Timer { interval: 1500; repeat: true; running: page.visible && win.visible; onTriggered: Profiles.watch() }

    PageHead {
        id: head
        title: Tr.s.nav_profiles
        text: Tr.s.pf_text
        NeonButton { visible: !!page.card.ours; kind: "quiet"; icon: "undo-2"; enabled: !Profiles.busy && !page.card.running; text: Tr.s.pf_undo; onClicked: Profiles.undo() }
        NeonButton {
            kind: "solid"
            icon: "rocket"
            busy: Profiles.busy
            enabled: !Profiles.busy && Profiles.pickedCount > 0
            text: page.leveled ? (Profiles.pickedCount > 0 ? Tr.f("pf_put", { n: Profiles.pickedCount }) : (page.card.running || rows.count === 0 ? Tr.s.pf_put_none : Tr.s.pf_put_done))
                               : (Profiles.pickedCount > 0 ? Tr.f("pf_apply", { n: Profiles.pickedCount }) : Tr.s.pf_apply_none)
            onClicked: Profiles.apply()
        }
    }

    // --- игры ----------------------------------------------------------------------------
    Column {
        id: side
        anchors { left: parent.left; top: head.bottom; topMargin: page.gap }
        width: 268
        spacing: 12
        Repeater {
            model: Profiles.cards
            Card {
                id: game
                required property string key
                required property string name
                required property bool found
                required property bool running
                required property int heavy
                required property string level
                readonly property bool good: key === "gta5" || heavy === 0
                readonly property bool chosen: Profiles.current === key
                width: side.width
                height: 82
                padding: 14
                hoverable: true
                active: chosen
                opacity: found || running ? 1 : 0.6
                activeFocusOnTab: true
                Accessible.role: Accessible.RadioButton
                Accessible.name: name
                Accessible.checked: chosen
                Keys.onSpacePressed: Profiles.select(key)
                Keys.onReturnPressed: Profiles.select(key)
                IconBox { id: pic; anchors { left: parent.left; verticalCenter: parent.verticalCenter } icon: game.key === "cs2" ? "crosshair" : "car"; size: 42; lit: game.chosen }
                Column {
                    anchors { left: pic.right; leftMargin: 14; right: parent.right; verticalCenter: parent.verticalCenter }
                    spacing: 3
                    Label { width: parent.width; text: game.name; font.weight: Font.DemiBold; wrapMode: Text.WordWrap; maximumLineCount: 2; lineHeight: 1.0 }
                    Label {
                        width: parent.width
                        font.pixelSize: 12
                        text: game.running ? Tr.s.pf_running : (!game.found ? Tr.s.pf_missing
                              : (game.key === "gta5" ? Tr.f("pf_now", { level: Tr.s["pf_level_" + (game.level || "own")] })
                              : (game.heavy > 0 ? Tr.f("pf_heavy", { n: game.heavy }) : Tr.s.pf_light)))
                        color: game.running ? Theme.warn : (!game.found ? Theme.faint : (game.good ? Theme.ok : Theme.warn))
                    }
                }
                MouseArea { anchors.fill: parent; anchors.margins: -14; cursorShape: Qt.PointingHandCursor; onClicked: Profiles.select(game.key) }
            }
        }
    }
    Card {
        id: safe
        anchors { left: parent.left; bottom: parent.bottom }
        width: side.width
        height: safeText.implicitHeight + 74
        padding: 18
        Row {
            id: safeHead
            spacing: 10
            Icon { name: "shield-check"; size: 19; weight: 2; color: Theme.ok; anchors.verticalCenter: parent.verticalCenter }
            Label { text: Tr.s.pf_safe; strong: true; font.pixelSize: 14 }
        }
        Label { id: safeText; anchors { left: parent.left; right: parent.right; top: safeHead.bottom; topMargin: 10 } text: Tr.s.pf_safe_text; color: Theme.dim; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.2 }
    }

    // --- настройки -----------------------------------------------------------------------------
    Card {
        id: table
        anchors { left: side.right; leftMargin: page.gap; right: parent.right; top: side.top; bottom: parent.bottom }
        padding: 18
        Column {
            id: tableHead
            width: parent.width
            spacing: 10
            visible: rows.count > 0
            Segmented {
                visible: page.leveled
                options: Profiles.levels
                value: Profiles.level
                onPicked: key => Profiles.setLevel(key)
            }
            Label {
                visible: page.leveled
                width: parent.width
                text: Profiles.levelText + (Profiles.levelHint ? "\n" + Profiles.levelHint : "")
                color: Profiles.level === "ultralow" ? Theme.warn : Theme.dim
                font.pixelSize: 12
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                lineHeight: 1.15
            }
            Item {
                width: parent.width
                height: 22
                Label { anchors { left: parent.left; verticalCenter: parent.verticalCenter } text: Tr.s.pf_eats; strong: true; font.pixelSize: 15 }
                Label { anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter } text: Tr.s.pf_columns; color: Theme.faint; font.pixelSize: 12 }
            }
        }
        ListView {
            id: rows
            anchors { left: parent.left; right: parent.right; rightMargin: -8; top: tableHead.bottom; topMargin: 6; bottom: parent.bottom; bottomMargin: -8 }
            clip: true
            model: Profiles.rows
            spacing: 2
            boundsBehavior: Flickable.StopAtBounds
            delegate: Item {
                id: row
                required property string key
                required property string icon_
                required property int gain
                required property string needs
                required property string title
                required property string text
                required property string now
                required property string goal
                required property bool change
                required property bool lighter
                required property bool picked
                readonly property color tone: lighter ? Theme.ok : Theme.accent
                width: ListView.view.width - 8
                height: Math.max(56, words.implicitHeight + 18)
                opacity: change ? 1 : 0.6
                Accessible.role: Accessible.CheckBox
                Accessible.name: title
                Accessible.checked: picked
                activeFocusOnTab: change
                Keys.onSpacePressed: Profiles.toggle(key)
                Tick { id: tick; anchors { left: parent.left; verticalCenter: parent.verticalCenter } checked: row.picked; focused: row.activeFocus; done: !row.change }
                IconBox { id: pic2; anchors { left: tick.right; leftMargin: 14; verticalCenter: parent.verticalCenter } icon: row.icon_; tone: page.loads[row.needs] || Theme.accent; size: 34; lit: row.change }
                Column {
                    id: words
                    anchors { left: pic2.right; leftMargin: 14; right: power.left; rightMargin: 14; verticalCenter: parent.verticalCenter }
                    spacing: 2
                    Label { width: parent.width; text: row.title; font.weight: Font.Medium }
                    Label { width: parent.width; text: row.text; color: Theme.dim; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.12 }
                }
                Row {
                    id: power
                    anchors { right: change.left; rightMargin: 18; verticalCenter: parent.verticalCenter }
                    width: 34
                    spacing: 4
                    Repeater {
                        model: 3
                        Rectangle {
                            required property int index
                            anchors.bottom: parent.bottom
                            width: 6; height: 8 + index * 5; radius: 2
                            color: index < row.gain ? (row.change ? row.tone : Theme.faint) : Theme.alpha(Theme.lineHi, 0.5)
                        }
                    }
                }
                Row {
                    id: change
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    width: 176
                    spacing: 7
                    layoutDirection: Qt.RightToLeft
                    Chip { visible: row.change; anchors.verticalCenter: parent.verticalCenter; text: row.goal; tone: row.tone }
                    Icon { visible: row.change; anchors.verticalCenter: parent.verticalCenter; name: "chevron-right"; size: 14; color: Theme.faint }
                    Chip { anchors.verticalCenter: parent.verticalCenter; text: row.now; tone: row.change && row.lighter ? Theme.warn : Theme.dim; icon: row.change ? "" : "check" }
                }
                MouseArea { anchors.fill: parent; enabled: row.change; cursorShape: Qt.PointingHandCursor; onClicked: Profiles.toggle(row.key) }
            }
        }
        Empty {
            visible: rows.count === 0 && Profiles.loaded
            anchors.centerIn: parent
            icon: page.card.running ? "gamepad-2" : "folder-search"
            title: page.card.running ? Tr.s.pf_running : Tr.s.pf_missing
            text: !page.card.running ? Tr.s.pf_missing_text : (page.card.key === "gta5" ? Tr.s.pf_running_gta5_text : Tr.s.pf_running_text) + (page.card.who ? "\n\n" + Tr.f("pf_open", { who: page.card.who }) : "")
        }
    }
}
