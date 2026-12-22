import QtQuick
import "../components"

// Кто занял оперативную память, и кнопка, чтобы вежливо закрыть лишнее перед игрой.
Item {
    id: page
    Component.onCompleted: Check.refreshMemory()
    Timer { interval: 5000; repeat: true; running: page.visible && win.visible; onTriggered: Check.refreshMemory() }

    Card {
        id: sum
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 92
        readonly property color tint: Stats.ram >= 90 ? Theme.mute : (Stats.ram >= 78 ? Theme.warn : Theme.ok)
        IconBox { id: badge; anchors { left: parent.left; verticalCenter: parent.verticalCenter } icon: "memory-stick"; size: 46; tone: sum.tint }
        Column {
            anchors { left: badge.right; leftMargin: 16; right: big.left; rightMargin: 24; verticalCenter: parent.verticalCenter }
            spacing: 9
            Label { width: parent.width; text: Stats.ram >= 78 ? Tr.s.mem_tight : Tr.s.mem_fine; font.weight: Font.DemiBold }
            Meter { width: parent.width; height: 8; value: Stats.ram / 100; tone: sum.tint }
        }
        Column {
            id: big
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            Heading { anchors.right: parent.right; text: Math.round(Stats.ram) + "%"; font.pixelSize: 27; font.weight: Font.Bold; color: sum.tint }
            Label { anchors.right: parent.right; text: Tr.f("ram_of", { used: Fmt.num(Stats.ramUsed, 1), total: Fmt.num(Stats.ramTotal, 0) }); color: Theme.dim; font.pixelSize: 12 }
        }
    }
    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: sum.bottom; topMargin: 8; bottom: parent.bottom; leftMargin: -12; rightMargin: -14 }
        leftMargin: 12; rightMargin: 14; topMargin: 6; bottomMargin: 10
        clip: true
        spacing: 8
        model: Check.eaters
        boundsBehavior: Flickable.StopAtBounds
        readonly property real most: count > 0 ? Math.max(1, model.get(0).size) : 1
        delegate: Card {
            id: row
            required property string exe
            required property string name
            required property string path
            required property real size
            required property int count
            required property bool busy
            required property bool locked
            width: ListView.view.width - 26
            height: 54
            padding: 0
            radius: 14
            hoverable: true
            AppIcon { id: pic; size: 28; path: row.path; anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter } }
            Column {
                anchors { left: pic.right; leftMargin: 14; verticalCenter: parent.verticalCenter }
                width: 236
                Label { width: parent.width; text: row.name; font.weight: Font.Medium }
                Label { width: parent.width; text: row.count > 1 ? Tr.f("mem_copies", { n: row.count }) : row.exe; color: Theme.faint; font.pixelSize: 12 }
            }
            Meter { anchors { left: pic.right; leftMargin: 264; right: amount.left; rightMargin: 16; verticalCenter: parent.verticalCenter } value: row.size / list.most; tone: row.locked ? Theme.faint : Theme.accent }
            Heading { id: amount; anchors { right: act.left; rightMargin: 16; verticalCenter: parent.verticalCenter } width: 84; horizontalAlignment: Text.AlignRight; text: Fmt.size(row.size); font.pixelSize: 15 }
            Item {
                id: act
                anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                width: 128
                height: 34
                NeonButton { anchors.right: parent.right; visible: !row.locked; compact: true; icon: "x"; busy: row.busy; enabled: !row.busy; text: Tr.s.mem_close; onClicked: Check.close(row.exe) }
                Chip { anchors { right: parent.right; verticalCenter: parent.verticalCenter } visible: row.locked; icon: "lock"; text: Tr.s.mem_needed }
            }
        }
    }
}
