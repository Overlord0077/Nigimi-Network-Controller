import QtQuick
import "../components"

// Первое включение: микрофон, наушники и одна кнопка.
Card {
    id: root
    readonly property bool going: Mic.busy === "setup" || Mic.busy === "link"
    height: body.implicitHeight + padding * 2
    active: true
    padding: 18
    z: 5
    Column {
        id: body
        anchors { left: parent.left; right: parent.right }
        spacing: 12
        Item {
            width: parent.width
            height: 44
            IconBox { id: badge; anchors.verticalCenter: parent.verticalCenter; icon: "mic"; size: 44 }
            Column {
                anchors { left: badge.right; leftMargin: 16; right: parent.right; verticalCenter: parent.verticalCenter }
                spacing: 3
                Label { width: parent.width; text: Tr.s.snd_start; strong: true; font.pixelSize: 15 }
                Label { width: parent.width; text: Mic.note !== "" ? Mic.note : (Mic.mics.length === 0 ? Tr.s.snd_no_mic : Tr.s.snd_start_text); color: Mic.note !== "" || Mic.mics.length === 0 ? Theme.warn : Theme.dim; font.pixelSize: 13 }
            }
        }
        Row {
            width: parent.width
            spacing: 12
            readonly property real cell: (width - go.width - spacing * 2) / 2
            SoundDevice { width: parent.cell; icon: "mic"; list: Mic.mics; value: Mic.mic; onPicked: (key) => Mic.setMic(key) }
            SoundDevice { width: parent.cell; icon: "headphones"; list: Mic.phonesList; value: Mic.phones; onPicked: (key) => Mic.setPhones(key) }
            NeonButton { id: go; width: Math.max(150, implicitWidth); kind: "solid"; icon: "zap"; busy: root.going; enabled: !root.going && Mic.mic !== ""; text: root.going ? Tr.s.snd_going : Tr.s.snd_go; onClicked: Mic.setup() }
        }
        Item {
            width: parent.width
            height: words.implicitHeight
            Column {
                id: words
                anchors { left: parent.left; right: site.left; rightMargin: 12 }
                spacing: 2
                Label { width: parent.width; text: Tr.s.snd_cable; color: Theme.dim; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                // так просит автор: эти слова должны быть видны до установки
                Label { width: parent.width; text: "The origin of VB-CABLE: www.vb-cable.com. VB-CABLE is a donationware, all participations are welcome."; color: Theme.faint; font.pixelSize: 11; wrapMode: Text.WordWrap; elide: Text.ElideNone }
            }
            NeonButton { id: site; anchors { right: parent.right; verticalCenter: parent.verticalCenter } kind: "quiet"; compact: true; icon: "external-link"; text: "vb-cable.com"; onClicked: App.openUrl("https://www.vb-cable.com") }
        }
    }
}
