import QtQuick

// Один звук: послушать, отметить, дать клавишу.
Card {
    id: row
    required property string key
    required property string name
    required property string where
    required property real length
    required property real bytes
    required property bool star
    required property string combo
    required property string wrong
    required property bool fresh
    readonly property bool current: Sounds.current === row.key
    height: 54
    padding: 0
    radius: 14
    hoverable: true
    active: current
    MouseArea { anchors.fill: parent; onDoubleClicked: Sounds.press(row.key) }
    NeonButton {
        id: play
        anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter }
        width: 38; height: 36
        compact: true
        kind: row.current ? "solid" : "outline"
        icon: row.current && !Sounds.paused ? "pause" : "play"
        Accessible.name: row.name
        onClicked: Sounds.press(row.key)
    }
    Column {
        anchors { left: play.right; leftMargin: 14; right: acts.left; rightMargin: 14; verticalCenter: parent.verticalCenter }
        spacing: 1
        Item {
            width: parent.width
            height: title.height
            Label { id: title; anchors.left: parent.left; width: Math.min(implicitWidth, parent.width - (newly.visible ? newly.width + 8 : 0)); text: row.name; font.weight: Font.Medium }
            Label { id: newly; visible: row.fresh; anchors { left: title.right; leftMargin: 8; baseline: title.baseline } text: Tr.s.snd_new; color: Theme.ok; font.pixelSize: 12; font.weight: Font.Medium }
        }
        Label { width: parent.width; text: Fmt.clock(row.length) + "  ·  " + Fmt.size(row.bytes) + (row.where !== "" ? "  ·  " + row.where : ""); color: Theme.faint; font.pixelSize: 12 }
    }
    Row {
        id: acts
        anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
        spacing: 2
        TitleButton { opacity: row.hovered ? 1 : 0; anchors.verticalCenter: parent.verticalCenter; icon: "eye-off"; tip: Tr.s.snd_hide; danger: true; onClicked: Sounds.hide(row.key) }
        TitleButton { opacity: row.hovered ? 1 : 0; anchors.verticalCenter: parent.verticalCenter; icon: "folder-open"; tip: Tr.s.files_show; onClicked: Sounds.reveal(row.key) }
        TitleButton { anchors.verticalCenter: parent.verticalCenter; icon: "star"; lit: row.star; tip: row.star ? Tr.s.snd_unstar : Tr.s.snd_star; onClicked: Sounds.star(row.key) }
        Item { width: 6; height: 1 }
        KeyField { anchors.verticalCenter: parent.verticalCenter; width: 190; height: 36; value: row.combo; error: row.wrong; onPicked: (v) => Sounds.setKey(row.key, v) }
    }
}
