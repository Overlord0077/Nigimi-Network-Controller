import QtQuick

// Первый запуск: коротко, что это, и выбор темы.
Item {
    id: root
    visible: opacity > 0
    opacity: Settings.welcomeDone ? 0 : 1
    Behavior on opacity { NumberAnimation { duration: 260 } }

    Rectangle { anchors.fill: parent; color: "#d804050a" }
    MouseArea { anchors.fill: parent; hoverEnabled: true; enabled: root.visible; onWheel: (w) => w.accepted = true }
    Item {
        anchors.centerIn: parent
        width: 760
        height: body.implicitHeight + 72
        NeonRect { anchors.fill: parent; radius: 26; stroke: 1.5; spread: 24; glow: 0.55; inner: 0.10; sweep: 1; fillA: "#fa0d111c"; fillB: "#fa090b14" }
        Column {
            id: body
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 36 }
            spacing: 20
            Row {
                width: parent.width
                spacing: 20
                Image {
                    source: "image://mark/" + String(Theme.accent).replace("#", "") + "/" + String(Theme.accent2).replace("#", "")
                    sourceSize: Qt.size(192, 192)
                    width: 84; height: 84; smooth: true; mipmap: true
                }
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 8
                    Heading { width: 560; text: Tr.s.hi_title; font.pixelSize: 30; font.weight: Font.Bold }
                    Label { width: 560; text: Tr.s.hi_text; color: Theme.dim; font.pixelSize: 15; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.25 }
                }
            }
            Item {
                width: parent.width; height: 42
                Label { anchors { left: parent.left; verticalCenter: parent.verticalCenter } text: Tr.s.hi_theme; strong: true; font.pixelSize: 16 }
                Dropdown {
                    anchors.right: parent.right
                    width: 176
                    model: Lang.languages
                    textRole: "text"
                    currentIndex: { for (var i = 0; i < Lang.languages.length; i++) if (Lang.languages[i].key === Lang.code) return i; return 0 }
                    onActivated: (i) => Settings.set("language", Lang.languages[i].key)
                }
            }
            Row {
                id: themes
                width: parent.width
                spacing: 12
                Repeater {
                    model: ["arcane", "tomb", "sakura", "emerald", "crimson"]
                    ThemeCard {
                        required property string modelData
                        width: (themes.width - 48) / 5
                        height: 96
                        key: modelData
                        title: Tr.s["theme_" + modelData]
                        selected: Theme.name === modelData
                        onClicked: Settings.set("theme", modelData)
                    }
                }
            }
            Card {
                width: parent.width; height: 74; padding: 8
                OptionRow { icon: "rocket"; divider: false; title: Tr.s.set_autostart; text: Tr.s.set_autostart_text; width: parent.width - 16; anchors.horizontalCenter: parent.horizontalCenter
                    NeonSwitch { checked: Settings.autostart; busy: App.autostartBusy; label: Tr.s.set_autostart; onToggled: (v) => App.setAutostart(v) } }
            }
            Item {
                width: parent.width; height: 46
                Label { anchors { left: parent.left; right: go.left; rightMargin: 24; verticalCenter: parent.verticalCenter } text: Tr.s.hi_tray; color: Theme.dim; font.pixelSize: 13; wrapMode: Text.WordWrap; elide: Text.ElideNone; lineHeight: 1.2 }
                NeonButton { id: go; anchors.right: parent.right; height: 46; kind: "solid"; icon: "swords"; fontSize: 16; text: Tr.s.hi_go; onClicked: Settings.set("welcome_done", true) }
            }
        }
    }
}
