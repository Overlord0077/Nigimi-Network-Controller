pragma Singleton
import QtQuick

// Общее время для фоновых анимаций. Идёт 30 раз в секунду, а не на каждом кадре
// монитора: глазу хватает, а видеокарта отдыхает. В неактивном окне замирает.
QtObject {
    id: clock
    property real time: 0
    property bool running: true
    property real rate: 1
    property Timer timer: Timer {
        interval: 33
        repeat: true
        running: clock.running && Theme.motion
        onTriggered: clock.time += 0.033 * clock.rate
    }
}
