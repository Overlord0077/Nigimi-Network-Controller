import QtQuick
import QtQuick.Window

// Карточка с картинкой: окно, экран или готовое видео.
Card {
    id: root
    property string name: ""
    property string note: ""
    property string path: ""   // чей значок показать
    property string icon: ""   // или какой значок нарисовать
    property string shot: ""
    property string badge: ""  // надпись в углу картинки
    property bool chosen: false
    property bool fill: false
    default property alias extra: slot.data
    signal clicked()
    padding: 8
    radius: 14
    hoverable: true
    active: chosen
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: name
    Accessible.onPressAction: root.clicked()
    Keys.onReturnPressed: root.clicked()
    Keys.onSpacePressed: root.clicked()

    Rectangle { id: well; anchors { left: parent.left; right: parent.right; top: parent.top } height: Math.round(width * 9 / 16); radius: 8; color: Theme.well }
    AppIcon { visible: picture.status !== Image.Ready && root.icon === ""; anchors.centerIn: well; size: 40; path: root.path; letter: root.name; opacity: 0.8 }
    Icon { visible: picture.status !== Image.Ready && root.icon !== ""; anchors.centerIn: well; name: root.icon || "circle"; size: 38; color: Theme.alpha(Theme.accent, 0.8) }
    Image {
        id: picture
        anchors.fill: well
        source: width > 0 ? root.shot : ""
        sourceSize: Qt.size(Math.round(width * Screen.devicePixelRatio), Math.round(height * Screen.devicePixelRatio))
        fillMode: Image.PreserveAspectFit
        cache: root.fill
        asynchronous: root.fill
    }
    Rectangle {
        visible: root.badge !== ""
        anchors { right: well.right; bottom: well.bottom; margins: 6 }
        width: time.implicitWidth + 12; height: 20; radius: 6
        color: Theme.alpha(Theme.bg, 0.82)
        Label { id: time; anchors.centerIn: parent; text: root.badge; font.pixelSize: 11; strong: true }
    }
    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.clicked() }
    AppIcon { id: small; visible: root.icon === "" && root.path !== ""; anchors { left: parent.left; leftMargin: 2; verticalCenter: words.verticalCenter } size: 24; path: root.path; letter: root.name }
    Icon { id: sign; visible: !small.visible && root.icon !== ""; anchors { left: parent.left; leftMargin: 4; verticalCenter: words.verticalCenter } name: root.icon || "circle"; size: 20; color: Theme.accent }
    Column {
        id: words
        anchors { left: small.visible || sign.visible ? small.right : parent.left; leftMargin: small.visible || sign.visible ? 9 : 4; right: slot.left; rightMargin: 4; top: well.bottom; bottom: parent.bottom; topMargin: (parent.height - well.height - height_) / 2 }
        readonly property real height_: first.implicitHeight + second.implicitHeight + spacing
        spacing: 1
        Label { id: first; width: parent.width; text: root.name; font.pixelSize: 13; font.weight: Font.Medium }
        Label { id: second; width: parent.width; text: root.note; color: Theme.dim; font.pixelSize: 11 }
    }
    Row { id: slot; anchors { right: parent.right; verticalCenter: words.verticalCenter } }
}
