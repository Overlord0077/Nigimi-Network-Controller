import QtQuick
import "../components"

// Разовые действия и планы питания.
Item {
    id: page
    readonly property int gap: Theme.gap
    Component.onCompleted: Tools.refreshPlans()

    Grid {
        id: grid
        width: page.width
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
                required property int index
                width: grid.cell
                height: grid.cellH
                padding: 14
                hoverable: true
                active: busy
                tone: danger ? Theme.warn : Theme.turn(index + Math.floor(index / 2))
                tone2: tone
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
        width: page.width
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
}
