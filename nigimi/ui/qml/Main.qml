import QtQuick
import QtQuick.Window
import "components"
import "pages"

Window {
    id: win
    width: 1180
    height: 760
    minimumWidth: 1120
    minimumHeight: 660
    visible: false
    title: "Nigimi"
    color: Theme.bg
    flags: Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinMaxButtonsHint | Qt.WindowSystemMenuHint

    readonly property var pages: [
        { key: "dashboard", icon: "layout-dashboard" },
        { key: "game", icon: "zap" },
        { key: "sounds", icon: "music" },
        { key: "video", icon: "video" },
        { key: "profiles", icon: "gamepad-2" },
        { key: "pc", icon: "gauge" },
        { key: "check", icon: "stethoscope" },
        { key: "network", icon: "network" },
        { key: "tweaks", icon: "sliders-horizontal" },
        { key: "files", icon: "folder-search" },
        { key: "tools", icon: "wrench" },
        { key: "rollback", icon: "history" },
        { key: "settings", icon: "settings" }
    ]
    readonly property var sources: ({
        "dashboard": "pages/Dashboard.qml", "game": "pages/GamePage.qml", "sounds": "pages/SoundsPage.qml", "profiles": "pages/ProfilesPage.qml",
        "video": "pages/VideoPage.qml", "pc": "pages/PcPage.qml", "check": "pages/CheckPage.qml", "network": "pages/NetPage.qml", "tweaks": "pages/TweaksPage.qml",
        "files": "pages/FilesPage.qml", "tools": "pages/ToolsPage.qml",
        "rollback": "pages/RollbackPage.qml", "settings": "pages/SettingsPage.qml"
    })
    readonly property bool wide: visibility === Window.Maximized || visibility === Window.FullScreen

    LayoutMirroring.enabled: Tr.rtl
    LayoutMirroring.childrenInherit: true

    // человек играет, а окно открыто на втором мониторе: ни одного лишнего кадра, видеокарта нужна игре
    Binding { target: Clock; property: "running"; value: win.visible && win.visibility !== Window.Minimized && (win.active || !Game.active) }
    Binding { target: Clock; property: "front"; value: win.active }

    Rectangle { anchors.fill: parent; color: Theme.bg }

    Backdrop {
        anchors.fill: parent
        name: Theme.backdrop
        power: Game.active ? 1 : 0
        origin: Qt.vector2d(side.width + (width - side.width) * 0.26, height * 0.40)
    }

    // --- заголовок ---------------------------------------------------------------------
    Item {
        id: bar
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 54
        z: 5

        DragHandler {
            target: null
            onActiveChanged: if (active) win.startSystemMove()
        }
        TapHandler {
            onDoubleTapped: win.wide ? win.showNormal() : win.showMaximized()
        }

        Row {
            anchors { left: parent.left; leftMargin: 20; verticalCenter: parent.verticalCenter }
            spacing: 12
            Image {
                anchors.verticalCenter: parent.verticalCenter
                source: "image://mark/" + String(Theme.accent).replace("#", "") + "/" + String(Theme.accent2).replace("#", "")
                sourceSize: Qt.size(64, 64)
                width: 30; height: 30
                smooth: true; mipmap: true
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "NIGIMI"
                color: Theme.text
                font.family: Theme.display
                font.weight: Font.Bold
                font.pixelSize: 20
                font.letterSpacing: 3
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                anchors.verticalCenterOffset: 1
                text: "OVERLORD " + App.shortVersion
                color: Theme.accent
                font.family: Theme.display
                font.weight: Font.Medium
                font.pixelSize: 11
                font.letterSpacing: 2
            }
        }

        Row {
            anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
            spacing: 4
            Chip {
                anchors.verticalCenter: parent.verticalCenter
                visible: App.updateVersion !== ""
                text: App.updateText
                icon: "download"
                tone: Theme.warn
                MouseArea { anchors.fill: parent; enabled: !App.updating; cursorShape: Qt.PointingHandCursor; onClicked: App.getUpdate() }
            }
            Item { width: 8; height: 1 }
            Repeater {
                model: [
                    { icon: "picture-in-picture-2", tip: "mini", act: function () { App.toggleMini() } },
                    { icon: "minus", tip: "minimize", act: function () { win.showMinimized() } },
                    { icon: "x", tip: "to_tray", act: function () { App.hide() } }
                ]
                TitleButton {
                    required property var modelData
                    icon: modelData.icon
                    tip: Tr.s[modelData.tip]
                    onClicked: modelData.act()
                }
            }
        }
    }

    // --- меню ----------------------------------------------------------------------------
    Item {
        id: side
        anchors { left: parent.left; top: bar.bottom; bottom: parent.bottom }
        width: 216

        Column {
            id: menu
            // в низком окне пункты чуть ниже, чтобы меню не наехало на состояние программы
            readonly property int cell: Math.min(44, Math.floor((side.height - 100) / win.pages.length) - spacing)
            anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: 6; leftMargin: 14; rightMargin: 12 }
            spacing: 2
            Repeater {
                model: win.pages
                NavItem {
                    required property var modelData
                    height: menu.cell
                    width: menu.width
                    icon: modelData.icon
                    text: Tr.s["nav_" + modelData.key]
                    current: App.page === modelData.key
                    badge: modelData.key === "network" ? Net.ruleCount : (modelData.key === "rollback" ? Journal.activeCount : 0)
                    lamp: modelData.key === "video" && Video.state === "film"
                    onClicked: App.page = modelData.key
                }
            }
        }

        StateBadge {
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 14; rightMargin: 12; bottomMargin: 18 }
        }
    }

    // --- страница --------------------------------------------------------------------------
    Loader {
        id: page
        anchors { left: side.right; right: parent.right; top: bar.bottom; bottom: parent.bottom; leftMargin: 8; rightMargin: 24; bottomMargin: 20; topMargin: 4 }
        source: win.sources[App.page] || win.sources["dashboard"]
        onLoaded: if (Theme.motion) appear.restart()
        ParallelAnimation {
            id: appear
            NumberAnimation { target: page.item; property: "opacity"; from: 0; to: 1; duration: 240; easing.type: Easing.OutCubic }
            NumberAnimation { target: shift; property: "y"; from: 14; to: 0; duration: 300; easing.type: Easing.OutCubic }
        }
        transform: Translate { id: shift }
    }

    // в саундпаде внизу проигрыватель: сообщения поднимаем над ним, чтобы не закрывали громкость
    Toasts { anchors { right: parent.right; bottom: parent.bottom; rightMargin: 24; bottomMargin: App.page === "sounds" && App.soundsTab === "list" ? 146 : 24 } z: 20 }
    ConfirmDialog { id: dialog; anchors.fill: parent; z: 30 }
    Welcome { anchors.fill: parent; z: 28 }
    function confirm(options) { dialog.ask(options) }

    // --- края окна ---------------------------------------------------------------------------
    Repeater {
        model: win.wide ? [] : [Qt.LeftEdge, Qt.RightEdge, Qt.TopEdge, Qt.BottomEdge, Qt.LeftEdge | Qt.TopEdge,
                                Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge, Qt.RightEdge | Qt.BottomEdge]
        MouseArea {
            required property int modelData
            readonly property bool l: modelData & Qt.LeftEdge
            readonly property bool r: modelData & Qt.RightEdge
            readonly property bool t: modelData & Qt.TopEdge
            readonly property bool b: modelData & Qt.BottomEdge
            z: 40
            x: r ? win.width - width : (l ? 0 : 10)
            y: b ? win.height - height : (t ? 0 : 10)
            width: (l || r) ? ((t || b) ? 10 : 5) : win.width - 20
            height: (t || b) ? ((l || r) ? 10 : 5) : win.height - 20
            cursorShape: ((l && t) || (r && b)) ? Qt.SizeFDiagCursor : (((r && t) || (l && b)) ? Qt.SizeBDiagCursor : ((l || r) ? Qt.SizeHorCursor : Qt.SizeVerCursor))
            onPressed: win.startSystemResize(modelData)
        }
    }

    Rectangle {
        anchors.fill: parent
        visible: !win.wide
        color: "transparent"
        border.width: 1
        border.color: Theme.alpha(win.active ? Theme.accent : Theme.lineHi, 0.35)
        radius: 8
        z: 50
    }
}
