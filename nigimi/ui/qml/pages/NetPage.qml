import QtQuick
import "../components"

// Сеть: программы, связь и DNS на одной странице.
Item {
    Loader {
        anchors.fill: parent
        source: ({ "programs": "NetworkPage.qml", "link": "LinkPage.qml", "dns": "DnsPage.qml" })[App.networkTab]
    }
}
