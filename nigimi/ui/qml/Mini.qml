import QtQuick
import QtQuick.Window
import "components"

// Мини-панель поверх всего. На рабочем столе её берут мышью и ставят куда угодно, правый щелчок открывает меню.
// В игре мышь и клавиатура проходят сквозь неё. Вокруг оставлено место под свечение.
Window {
    id: mini
    readonly property real edge: 4
    width: Math.ceil(face.width + 2 * edge)
    height: Math.ceil(face.height + 2 * edge)
    visible: false
    title: "Nigimi mini"
    color: "transparent"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
           | (Overlay.loose ? 0 : Qt.WindowTransparentForInput)
    signal dropped()
    signal asked()

    Item {
        id: face
        readonly property Item now: Overlay.kind === "card" ? card : strip
        anchors.centerIn: parent
        width: now.implicitWidth
        height: now.implicitHeight
        opacity: Overlay.modest ? 0.12 : 1  // стрелка мыши рядом в игре: человеку нужно то, что под панелью
        Behavior on opacity { NumberAnimation { duration: 160 } }
        Binding { target: face.now.cam; property: "aimed"; value: hand.aimed }
        MiniStrip { id: strip; anchors.fill: parent; visible: face.now === this; column: Overlay.kind === "column"; zoom: Overlay.zoom; back: Overlay.back; hot: hand.containsMouse }
        MiniCard { id: card; anchors.fill: parent; visible: face.now === this; zoom: Overlay.zoom; back: Overlay.back; hot: hand.containsMouse }
    }
    MouseArea {
        id: hand
        property point grab
        property bool carried: false
        readonly property bool aimed: containsMouse && over(mouseX, mouseY)
        // над камерой ли мышь: щелчок по ней начинает и останавливает съёмку
        function over(x, y) {
            const cam = face.now.cam, at = mapToItem(cam, x, y), more = 4 * Overlay.zoom
            return cam.visible && at.x > -more && at.y > -more && at.x < cam.width + more && at.y < cam.height + more
        }
        anchors.fill: parent
        enabled: Overlay.loose
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: aimed && !carried ? Qt.PointingHandCursor : (pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor)
        onPressed: (e) => { grab = Qt.point(e.x, e.y); carried = false; Overlay.hold(e.button === Qt.LeftButton) }
        onPositionChanged: (e) => {
            const dx = e.x - grab.x, dy = e.y - grab.y
            if (!(e.buttons & Qt.LeftButton) || (!carried && Math.abs(dx) + Math.abs(dy) < 4)) return
            carried = true
            mini.x += dx
            mini.y += dy
        }
        onReleased: carried ? mini.dropped() : Overlay.hold(false)
        onCanceled: Overlay.hold(false)
        onClicked: (e) => {
            if (e.button === Qt.RightButton) mini.asked()
            else if (!carried && over(e.x, e.y)) Video.toggle()
        }
        onDoubleClicked: (e) => { if (e.button === Qt.LeftButton && !over(e.x, e.y)) App.show() }
    }
}
