import QtQuick
import "../components"

// Разовые действия, планы питания и очистка диска.
Item {
    id: page
    readonly property int gap: Theme.gap
    readonly property real leftW: Math.round((width - gap) * 0.585)
    Component.onCompleted: { Tools.refreshPlans(); if (!Cleanup.scanned) Cleanup.scan() }

    PageHead { id: head; title: Tr.s.nav_tools; text: Tr.s.tools_text }

    Grid {
        id: grid
        anchors.left: parent.left
        y: head.height + page.gap
        width: page.leftW
        columns: 2
        spacing: 12
        readonly property real cell: (width - spacing) / 2
        readonly property real rows: 4
        readonly property real cellH: (page.height - y - plan.height - page.gap - spacing * 3) / rows
        Repeater {
            model: Tools.items
            Card {
                id: tool
                required property string key
                required property string icon
                required property bool danger
                required property bool busy
                width: grid.cell
                height: grid.cellH
                padding: 14
                hoverable: true
                active: busy
                tone: danger ? Theme.warn : Theme.accent
                tone2: danger ? Theme.warn : Theme.accent2
                activeFocusOnTab: true
                Accessible.role: Accessible.Button
                Accessible.name: Tr.s["tool_" + key]
                function go() {
                    if (busy) return
                    if (!danger) { Tools.run(key); return }
                    win.confirm({ title: Tr.s["tool_" + key], text: Tr.s["tool_" + key + "_ask"], accept: Tr.s.do_it, danger: true, onAccept: function () { Tools.run(tool.key) } })
                }
                Keys.onReturnPressed: go()
                Keys.onSpacePressed: go()
                IconBox { id: box; icon: tool.busy ? "loader-circle" : tool.icon; tone: tool.tone; size: 40; anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                    RotationAnimation on rotation { running: tool.busy; loops: Animation.Infinite; from: 0; to: 360; duration: 1000; onStopped: box.rotation = 0 }
                }
                Column {
                    anchors { left: box.right; leftMargin: 14; right: parent.right; verticalCenter: parent.verticalCenter }
                    spacing: 3
                    Label { width: parent.width; text: Tr.s["tool_" + tool.key]; id: toolName; font.weight: Font.DemiBold; wrapMode: Text.WordWrap; maximumLineCount: 2; lineHeight: 1.0 }
                    Label { width: parent.width; text: Tr.s["tool_" + tool.key + "_text"]; font.pixelSize: 12; color: Theme.dim; wrapMode: Text.WordWrap; maximumLineCount: toolName.lineCount > 1 || tool.height < 92 ? 2 : 3; lineHeight: 1.12 }
                }
                MouseArea { anchors.fill: parent; anchors.margins: -14; cursorShape: Qt.PointingHandCursor; onClicked: tool.go() }
            }
        }
    }

    Card {
        id: plan
        anchors { left: parent.left; bottom: parent.bottom }
        width: page.leftW
        // карточкам выше оставляем место, длинный список планов прокручивается
        readonly property real room: page.height - grid.y - page.gap - grid.spacing * 3 - 4 * 72 - 74
        height: Math.min(plans.implicitHeight, Math.max(38, room)) + 74
        padding: 16
        Row {
            id: planHead
            anchors.left: parent.left
            spacing: 10
            Icon { anchors.verticalCenter: parent.verticalCenter; name: "zap"; size: 17; weight: 2; color: Theme.accent }
            Label { text: Tr.s.plan_title; strong: true; font.pixelSize: 15 }
        }
        Flickable {
            id: planBox
            anchors { left: parent.left; right: parent.right; top: planHead.bottom; topMargin: 12; bottom: parent.bottom }
            contentHeight: plans.implicitHeight
            interactive: contentHeight > height + 1
            clip: interactive
            boundsBehavior: Flickable.StopAtBounds
            Flow {
                id: plans
                width: planBox.width
                spacing: 8
                Repeater {
                    model: Tools.plans
                    Chip {
                        required property string key
                        required property string name
                        required property bool current
                        selectable: true
                        selected: current
                        text: name
                        onClicked: if (!current) Tools.setPlan(key)
                    }
                }
                Chip {
                    visible: !Tools.hasMax
                    selectable: true
                    icon: "rocket"
                    text: Tr.s.plan_max
                    onClicked: Tools.setPlan("max")
                }
            }
        }
    }

    // --- очистка ------------------------------------------------------------------------------
    Card {
        id: clean
        anchors.right: parent.right
        y: grid.y
        width: page.width - page.leftW - page.gap
        height: page.height - y
        padding: 20
        Label { id: cleanHead; anchors.left: parent.left; text: Tr.s.clean_title; strong: true; font.pixelSize: 16 }
        NeonButton {
            anchors { right: parent.right; rightMargin: -8; verticalCenter: cleanHead.verticalCenter }
            kind: "quiet"; compact: true; icon: "refresh-cw"
            text: Tr.s.clean_scan
            busy: Cleanup.busy === "scan"
            enabled: Cleanup.busy === ""
            onClicked: Cleanup.scan()
        }
        Row {
            id: sum
            anchors { left: parent.left; top: cleanHead.bottom; topMargin: 14 }
            spacing: 8
            Heading { id: big; text: Fmt.pair(Cleanup.total)[0]; font.pixelSize: 44; font.weight: Font.Bold; color: Cleanup.total > 0 ? Theme.accent : Theme.dim }
            Heading { anchors.baseline: big.baseline; text: Fmt.pair(Cleanup.total)[1]; font.pixelSize: 19; color: Theme.dim }
        }
        Label { id: sumText; anchors { left: parent.left; top: sum.bottom; topMargin: 2 } text: Cleanup.busy === "scan" ? Tr.s.clean_scanning : Tr.s.clean_can; color: Theme.dim; font.pixelSize: 13 }
        Column {
            id: list
            anchors { left: parent.left; right: parent.right; top: sumText.bottom; topMargin: 14 }
            readonly property real rowH: Math.max(33, Math.min(47, (foot.y - y - 8) / 7))
            Repeater {
                model: Cleanup.items
                Item {
                    id: item
                    required property string key
                    required property string icon
                    required property real size
                    required property int files
                    required property bool checked
                    required property string mode
                    width: parent.width
                    height: list.rowH
                    opacity: files > 0 || mode === "scan" ? 1 : 0.55
                    Accessible.role: Accessible.CheckBox
                    Accessible.name: Tr.s["clean_" + key]
                    Accessible.checked: checked
                    activeFocusOnTab: true
                    Keys.onSpacePressed: Cleanup.toggle(key)
                    Rectangle {
                        id: tick
                        anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                        width: 20; height: 20; radius: 6
                        color: item.checked ? Theme.alpha(Theme.accent, 0.9) : Theme.well
                        border.width: item.activeFocus ? 2 : 1
                        border.color: item.checked || item.activeFocus ? Theme.accent : Theme.lineHi
                        Icon { anchors.centerIn: parent; visible: item.checked; name: "check"; size: 14; weight: 3; color: "#05070c" }
                    }
                    Column {
                        anchors { left: tick.right; leftMargin: 13; right: amount.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
                        spacing: 1
                        Label { width: parent.width; text: Tr.s["clean_" + item.key]; font.pixelSize: 13; font.weight: Font.Medium }
                        Label { width: parent.width; text: Tr.s["clean_" + item.key + "_text"]; font.pixelSize: 11; color: Theme.dim }
                    }
                    Label {
                        id: amount
                        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                        text: item.mode === "scan" ? "…" : Fmt.size(item.size)
                        font.family: Theme.display
                        font.pixelSize: 14
                        color: item.checked && item.files > 0 ? Theme.text : Theme.faint
                    }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: Cleanup.toggle(item.key) }
                }
            }
        }
        Column {
            id: foot
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            spacing: 12
            Label { width: parent.width; visible: page.height > 620; text: Tr.s.clean_note; font.pixelSize: 12; color: Theme.faint; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.15 }
            NeonButton {
                width: parent.width
                kind: "solid"
                icon: "brush-cleaning"
                busy: Cleanup.busy === "clean"
                enabled: Cleanup.busy === "" && Cleanup.total > 0
                text: Cleanup.total > 0 ? Tr.f("clean_go", { size: Fmt.size(Cleanup.total) }) : Tr.s.clean_empty
                onClicked: Cleanup.binChecked ? win.confirm({ title: Tr.s.clean_bin_title, text: Tr.s.clean_bin_text, accept: Tr.s.do_it, danger: true, onAccept: function () { Cleanup.clean() } }) : Cleanup.clean()
            }
        }
    }
}
