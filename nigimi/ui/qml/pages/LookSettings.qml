import QtQuick
import "../components"

// Вид окна: цвета и живой фон.
Scroller {
    id: root
    pad: 20
    spacing: 12

    Label { width: parent.width; text: Tr.s.set_colors; strong: true; font.pixelSize: 15 }
    Grid {
        id: colors
        width: parent.width
        columns: 5
        spacing: 12
        Repeater {
            model: Theme.names
            ThemeCard {
                required property string modelData
                width: (colors.width - 48) / 5
                height: 98
                key: modelData
                title: Tr.s["theme_" + modelData]
                selected: Theme.name === modelData
                onClicked: Settings.set("theme", modelData)
            }
        }
    }
    Item {
        width: parent.width
        height: 52
        Column {
            anchors { left: parent.left; right: moving.left; rightMargin: 24; bottom: parent.bottom; bottomMargin: 2 }
            spacing: 2
            Label { width: parent.width; text: Tr.s.set_backdrop; strong: true; font.pixelSize: 15 }
            Label { width: parent.width; text: Settings.animations ? Tr.s.set_backdrop_text : Tr.s.set_backdrop_off; color: Settings.animations ? Theme.dim : Theme.warn; font.pixelSize: 12 }
        }
        Row {
            id: moving
            anchors { right: parent.right; bottom: parent.bottom; bottomMargin: 6 }
            spacing: 12
            Label { anchors.verticalCenter: parent.verticalCenter; text: Tr.s.set_motion; color: Theme.dim; font.pixelSize: 13 }
            NeonSwitch { checked: Settings.animations; label: Tr.s.set_motion; onToggled: (v) => Settings.set("animations", v) }
        }
    }
    Grid {
        id: backs
        width: parent.width
        columns: 4
        spacing: 12
        Repeater {
            model: Theme.backdrops
            BackCard {
                required property string modelData
                width: (backs.width - 36) / 4
                key: modelData
                title: Tr.s["back_" + modelData]
                selected: Theme.backdrop === modelData
                // выбрали живой фон, значит, хотят, чтобы он двигался
                onClicked: { Settings.set("backdrop", modelData); if (!Settings.animations) Settings.set("animations", true) }
            }
        }
    }
}
