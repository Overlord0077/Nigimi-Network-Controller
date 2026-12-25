import QtQuick

// Квадратик с галочкой. Щёлкают по всей строке, поэтому сам он нажатий не ловит.
Rectangle {
    id: root
    property bool checked: false
    property bool focused: false
    property bool done: false
    width: 20
    height: 20
    radius: 6
    color: checked ? Theme.alpha(Theme.accent, 0.9) : Theme.well
    border.width: focused ? 2 : 1
    border.color: checked || focused ? Theme.accent : Theme.lineHi
    Icon { anchors.centerIn: parent; visible: root.checked || root.done; name: "check"; size: 14; weight: 3; color: root.checked ? Theme.onAccent : Theme.faint }
}
