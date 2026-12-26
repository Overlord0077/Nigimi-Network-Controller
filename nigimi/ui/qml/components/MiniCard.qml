import QtQuick

// Мини-панель карточкой: главное число крупно, остальные рядом в две строки.
Item {
    id: root
    property real zoom: 1
    property real back: 0.9
    property bool hot: false
    property alias cam: cam
    readonly property var picked: Settings.stripItems
    readonly property string lead: picked.indexOf("fps") >= 0 ? "fps" : (picked.indexOf("ping") >= 0 ? "ping" : "")
    readonly property var others: {
        const rest = []
        for (const key of picked) {
            if (key === lead || (key === "low" && lead === "fps")) continue
            rest.push(key)
            if (key === "net") rest.push("up")
        }
        return rest
    }
    readonly property color lamp: ({ "idle": Theme.accent, "game": Theme.ok, "mute": Theme.mute, "limit": Theme.limit })[App.stateName] || Theme.accent
    implicitWidth: flow.implicitWidth + (cam.visible ? 48 : 32) * zoom
    implicitHeight: Math.max(68 * zoom, flow.implicitHeight + 22 * zoom)

    MiniData { id: numbers }
    NeonRect {
        anchors.fill: parent
        radius: 16 * root.zoom
        spread: 2.5
        pad: 4
        stroke: 1.2
        glow: root.hot ? 0.8 : 0.35 * root.back
        lineAlpha: root.hot ? 1 : Math.min(1, root.back * 1.4)
        colorA: root.lamp
        colorB: Theme.accent2
        fillA: Theme.alpha(Theme.surfaceSolid, root.back)
        fillB: Theme.alpha(Theme.bg, root.back)
    }
    MiniCam { id: cam; anchors { right: parent.right; top: parent.top; margins: 7 * root.zoom } zoom: root.zoom }
    Row {
        id: flow
        anchors { left: parent.left; leftMargin: 16 * root.zoom; verticalCenter: parent.verticalCenter }
        spacing: 14 * root.zoom
        Item {
            visible: root.lead !== ""
            anchors.verticalCenter: parent.verticalCenter
            width: Math.max((root.lead === "fps" ? 110 : 82) * root.zoom, big.x + big.width + unit.width + 5 * root.zoom, under.width)
            height: 46 * root.zoom
            Icon { id: whose; visible: root.lead === "fps"; anchors { left: parent.left; verticalCenter: big.verticalCenter } name: numbers.icon("fps"); size: 20 * root.zoom; weight: 2.2; color: numbers.hue("fps") }
            MiniText { id: big; anchors { left: whose.visible ? whose.right : parent.left; leftMargin: whose.visible ? 7 * root.zoom : 0; top: parent.top } text: root.lead === "ping" ? Fmt.ms(Stats.ping) : numbers.value(root.lead); font.pixelSize: 27 * root.zoom; color: numbers.tone(root.lead) }
            Label { id: unit; anchors { left: big.right; leftMargin: 5 * root.zoom; baseline: big.baseline } text: numbers.unit(root.lead); font.pixelSize: 11 * root.zoom; color: Theme.dim }
            Row {
                id: under
                anchors { left: parent.left; bottom: parent.bottom }
                spacing: 4 * root.zoom
                Icon { visible: root.lead === "fps" && numbers.both; anchors.verticalCenter: parent.verticalCenter; name: numbers.icon("beside"); size: 12 * root.zoom; weight: 2.2; color: numbers.hue("fps") }
                Label { visible: root.lead === "fps" && numbers.both; text: Fmt.ms(numbers.beside); font.pixelSize: 11 * root.zoom; font.weight: Font.DemiBold; color: numbers.counting ? Theme.text : Theme.dim; rightPadding: 6 * root.zoom }
                Label { visible: root.lead === "fps" && root.picked.indexOf("low") >= 0; text: "1%"; font.pixelSize: 11 * root.zoom; color: Theme.dim }
                Label { visible: root.lead === "fps" && root.picked.indexOf("low") >= 0; text: numbers.value("low"); font.pixelSize: 11 * root.zoom; font.weight: Font.DemiBold; color: numbers.tone("low") }
                Label { visible: root.lead === "ping"; text: "± " + Fmt.ms(Stats.jitter); font.pixelSize: 11 * root.zoom; color: Theme.dim }
            }
        }
        Rectangle { visible: root.lead !== "" && root.others.length > 0; anchors.verticalCenter: parent.verticalCenter; width: 1; height: 38 * root.zoom; color: Theme.alpha(Theme.lineHi, 0.7) }
        Grid {
            visible: root.others.length > 0
            anchors.verticalCenter: parent.verticalCenter
            rows: Math.min(2, root.others.length)
            flow: Grid.TopToBottom
            columnSpacing: 10 * root.zoom
            rowSpacing: 6 * root.zoom
            verticalItemAlignment: Grid.AlignVCenter
            Repeater {
                model: root.others
                MiniCell { required property string modelData; key: modelData; data_: numbers; zoom: root.zoom }
            }
        }
    }
}
