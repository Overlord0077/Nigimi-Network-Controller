import QtQuick
import QtQuick.Shapes

// График с одной или двумя линиями. Плавно едет влево, пока приходят новые точки.
Item {
    id: root
    property var valuesA: []
    property var valuesB: []
    property color colorA: Theme.accent
    property color colorB: Theme.accent2
    property bool dual: false
    property bool grid: true
    property real minTop: 1
    property real lineWidth: 1.8
    property real ceiling: minTop
    property int points: 60
    clip: true

    function peak() {
        var m = minTop
        for (var i = 0; i < valuesA.length; i++) m = Math.max(m, valuesA[i])
        if (dual) for (var j = 0; j < valuesB.length; j++) m = Math.max(m, valuesB[j])
        return m * 1.12
    }
    function build(vals, closed) {
        var n = vals.length
        if (n < 2 || width <= 0 || height <= 0) return []
        var step = width / Math.max(1, points - 2)
        var out = []
        var x0 = width - (n - 1) * step + step
        for (var i = 0; i < n; i++) {
            var y = height - 2 - Math.min(1, Math.max(0, vals[i] / ceiling)) * (height - 8)
            out.push(Qt.point(x0 + i * step, y))
        }
        if (closed) {
            out.push(Qt.point(x0 + (n - 1) * step, height + 2))
            out.push(Qt.point(x0, height + 2))
            out.push(out[0])
        }
        return out
    }
    property var lineA: []
    property var areaA: []
    property var lineB: []
    function refresh() {
        ceiling = peak()
        lineA = build(valuesA, false)
        areaA = build(valuesA, true)
        lineB = dual ? build(valuesB, false) : []
        if (Theme.motion && visible) glide.restart()
        else strip.x = -width / Math.max(1, points - 2)
    }
    onValuesAChanged: refresh()
    onWidthChanged: refresh()
    onHeightChanged: refresh()

    Repeater {
        model: root.grid ? 3 : 0
        Rectangle {
            required property int index
            x: 0; width: root.width; height: 1
            y: Math.round(root.height * (index + 1) / 4)
            color: Theme.alpha(Theme.lineHi, 0.28)
        }
    }

    Item {
        id: strip
        width: root.width
        height: root.height
        NumberAnimation on x {
            id: glide
            running: false
            from: 0
            to: -root.width / Math.max(1, root.points - 2)
            duration: 1000
        }
        Shape {
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: "transparent"
                fillGradient: LinearGradient {
                    x1: 0; y1: 0; x2: 0; y2: root.height
                    GradientStop { position: 0; color: Theme.alpha(root.colorA, 0.34) }
                    GradientStop { position: 1; color: Theme.alpha(root.colorA, 0.0) }
                }
                PathPolyline { path: root.areaA }
            }
            ShapePath {
                strokeColor: Theme.alpha(root.colorB, 0.16); strokeWidth: root.lineWidth * 4.5; fillColor: "transparent"
                joinStyle: ShapePath.RoundJoin; capStyle: ShapePath.RoundCap
                PathPolyline { path: root.lineB }
            }
            ShapePath {
                strokeColor: root.colorB; strokeWidth: root.lineWidth; fillColor: "transparent"
                joinStyle: ShapePath.RoundJoin; capStyle: ShapePath.RoundCap
                PathPolyline { path: root.lineB }
            }
            ShapePath {
                strokeColor: Theme.alpha(root.colorA, 0.10); strokeWidth: root.lineWidth * 7; fillColor: "transparent"
                joinStyle: ShapePath.RoundJoin; capStyle: ShapePath.RoundCap
                PathPolyline { path: root.lineA }
            }
            ShapePath {
                strokeColor: Theme.alpha(root.colorA, 0.22); strokeWidth: root.lineWidth * 3.4; fillColor: "transparent"
                joinStyle: ShapePath.RoundJoin; capStyle: ShapePath.RoundCap
                PathPolyline { path: root.lineA }
            }
            ShapePath {
                strokeColor: Theme.mix(root.colorA, Qt.color("#ffffff"), 0.25); strokeWidth: root.lineWidth; fillColor: "transparent"
                joinStyle: ShapePath.RoundJoin; capStyle: ShapePath.RoundCap
                PathPolyline { path: root.lineA }
            }
        }
    }
}
