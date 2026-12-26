import QtQuick

// Камера в углу мини-панели: горит зелёным, пока снимает, и серая, когда нет. Бледно-зелёная помнит последние минуты.
Item {
    id: root
    property real zoom: 1
    property bool aimed: false  // над ней мышь: щелчок начнёт или остановит съёмку
    readonly property bool on: Video.state === "film"
    readonly property color tone: on ? Theme.ok : (Video.state === "keep" ? Theme.mix(Theme.dim, Theme.ok, 0.55) : Theme.dim)
    visible: Settings.stripCam
    width: 25 * zoom
    height: 17 * zoom
    Rectangle {
        anchors.fill: parent
        radius: 6 * root.zoom
        color: Theme.alpha(root.tone, root.on ? 0.24 : (root.aimed ? 0.16 : 0))
        border.width: root.on || root.aimed ? 1 : 0
        border.color: Theme.alpha(root.tone, 0.7)
    }
    Icon { anchors.centerIn: parent; name: "video"; size: 14 * root.zoom; weight: 2.4; color: root.aimed && !root.on ? Theme.text : root.tone }
}
