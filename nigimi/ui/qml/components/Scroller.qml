import QtQuick
import QtQuick.Controls.Basic as C

// Прокрутка с тонкой неоновой полосой.
Flickable {
    id: root
    default property alias items: column.data
    property alias spacing: column.spacing
    property real pad: 0
    contentWidth: width
    contentHeight: column.implicitHeight + pad * 2
    boundsBehavior: Flickable.StopAtBounds
    clip: true
    Column {
        id: column
        x: root.pad
        y: root.pad
        width: root.width - root.pad * 2 - (bar.visible ? 14 : 0)
    }
    C.ScrollBar.vertical: ThinBar { id: bar; policy: root.contentHeight > root.height + 1 ? C.ScrollBar.AlwaysOn : C.ScrollBar.AlwaysOff }
}
