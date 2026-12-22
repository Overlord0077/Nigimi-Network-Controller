pragma Singleton
import QtQuick

// Общее время для фоновых анимаций. Идёт 30 раз в секунду, а не на каждом кадре
// монитора: глазу хватает, а видеокарта отдыхает. В окне на заднем плане в 3 раза реже.
QtObject {
    id: clock
    property real time: 0
    property bool running: true
    property bool front: true
    property Timer timer: Timer {
        interval: clock.front ? 33 : 100
        repeat: true
        running: clock.running && Theme.motion
        onTriggered: clock.time += clock.front ? 0.033 : 0.035
    }
}
