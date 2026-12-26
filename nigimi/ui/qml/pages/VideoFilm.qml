import QtQuick
import QtQuick.Window
import "../components"

// Съёмка: что в кадре, большая кнопка, режим, громкость каждого звука и последние минуты.
Scroller {
    id: tab
    readonly property int gap: Theme.gap
    readonly property bool live: Window.window !== null && Window.window.visible && Window.window.visibility !== Window.Minimized
    readonly property bool filming: Video.state === "film"
    readonly property bool proof: Video.mode === "proof"
    onLiveChanged: Video.look(live)
    Component.onCompleted: Video.look(live)
    Component.onDestruction: Video.look(false)
    anchors { fill: parent; leftMargin: -20; rightMargin: -20; topMargin: -12 }
    pad: 20
    spacing: tab.gap

    VideoPick { id: pick }
    Notice { visible: Video.black; width: parent.width; kind: "warn"; text: Tr.s.vid_black_text }
    Notice { visible: !Video.black && Video.note !== ""; width: parent.width; kind: "warn"; text: Video.note }

    Row {
        width: parent.width
        spacing: tab.gap
        Column {
            id: left
            width: Math.round((parent.width - tab.gap) * 0.57)
            spacing: tab.gap

            // --- что в кадре ---
            Card {
                id: frame
                width: parent.width
                height: Math.round((width - 16) * 9 / 16) + 16
                padding: 8
                active: tab.filming
                tone: Theme.ok
                tone2: Theme.ok
                Rectangle { anchors.fill: parent; radius: 11; color: Theme.well }
                Image {
                    id: view
                    anchors.fill: parent
                    source: Video.view
                    sourceSize: Qt.size(Math.round(width * Screen.devicePixelRatio), Math.round(height * Screen.devicePixelRatio))
                    fillMode: Image.PreserveAspectFit
                    cache: false
                }
                Empty { visible: Video.view === ""; anchors.centerIn: parent; anchors.verticalCenterOffset: -16; icon: "video"; text: Tr.s.vid_no_picture }
                Rectangle {
                    id: plate
                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 8 }
                    height: 46
                    radius: 11
                    color: Theme.alpha(Theme.bg, 0.82)
                    border.width: 1
                    border.color: Theme.alpha(Theme.lineHi, 0.7)
                    AppIcon { id: face; visible: Video.goal.path !== ""; anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter } size: 26; path: Video.goal.path; letter: Video.goal.name }
                    Icon { visible: !face.visible; anchors.centerIn: face; name: Video.goal.kind === "screen" ? "monitor" : "gamepad-2"; size: 20; color: Theme.accent }
                    Column {
                        anchors { left: face.right; leftMargin: 10; right: swap.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
                        Label { width: parent.width; text: Video.goal.name; font.pixelSize: 13; font.weight: Font.Medium }
                        Label { width: parent.width; visible: text !== ""; text: Video.auto && Video.goal.kind !== "game" ? Tr.s.vid_auto_none : Video.goal.size; color: Theme.dim; font.pixelSize: 11 }
                    }
                    NeonButton { id: swap; anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter } compact: true; enabled: !tab.filming; icon: "app-window"; text: Tr.s.vid_change; onClicked: pick.open() }
                }
            }

            // --- кнопка ---
            Card {
                width: parent.width
                height: 96
                padding: 14
                RecordButton { id: big; anchors { left: parent.left; leftMargin: 4; verticalCenter: parent.verticalCenter } on: tab.filming; busy: Video.state === "wait"; onClicked: Video.toggle() }
                Column {
                    anchors { left: big.right; leftMargin: 18; right: later.visible ? later.left : parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                    spacing: 3
                    Heading { width: parent.width; elide: Text.ElideRight; text: tab.filming ? Fmt.clock(Video.length) : (Video.state === "wait" ? Tr.s.vid_wait : Tr.s.vid_start); font.pixelSize: tab.filming ? 24 : 18; color: tab.filming ? Theme.ok : Theme.text }
                    Label {
                        width: parent.width
                        color: Theme.dim
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                        maximumLineCount: 2
                        text: tab.filming ? Fmt.size(Video.size) + " · " + Video.live + " FPS" + (Video.skipped > 0 ? " · " + Tr.f("vid_skipped", { n: Video.skipped }) : "")
                                          : (Settings.hotkeyFilm !== "" ? Tr.f("vid_ready", { key: Settings.hotkeyFilm }) : Tr.s.vid_ready_bare)
                    }
                }
                NeonButton { id: later; visible: Video.keep; anchors { right: parent.right; verticalCenter: parent.verticalCenter } compact: true; enabled: Video.kept >= 3; icon: "history"; text: Tr.f("vid_save", { n: Video.minutes }); onClicked: Video.save() }
            }

            // --- последние минуты ---
            Card {
                width: parent.width
                height: last.implicitHeight + 24
                padding: 12
                Column {
                    id: last
                    anchors { left: parent.left; right: parent.right; leftMargin: 6; rightMargin: 6 }
                    spacing: 6
                    OptionRow {
                        icon: "history"; divider: false; lit: Video.keep
                        title: Tr.s.vid_keep
                        text: Settings.hotkeyFilmKeep !== "" ? Tr.f("vid_keep_text", { key: Settings.hotkeyFilmKeep }) : Tr.s.vid_keep_text_bare
                        NeonSwitch { checked: Video.keep; label: Tr.s.vid_keep; onToggled: (v) => Video.tune("keep", v) }
                    }
                    Segmented {
                        visible: Video.keep
                        x: 50
                        value: Video.minutes
                        options: [1, 3, 5, 10, 20].map((n) => ({ key: n, text: Tr.f("vid_min", { n: n }) }))
                        onPicked: (key) => Video.tune("minutes", key)
                    }
                }
            }
        }

        Column {
            width: parent.width - left.width - tab.gap
            spacing: tab.gap

            // --- режим ---
            Card {
                width: parent.width
                height: how.implicitHeight + 32
                padding: 16
                z: 2  // список размеров ложится поверх соседней карточки
                Column {
                    id: how
                    anchors { left: parent.left; right: parent.right }
                    spacing: 12
                    Segmented {
                        cell: (how.width - 8) / 2
                        value: Video.mode
                        options: [{ key: "normal", icon: "film", text: Tr.s.vid_normal }, { key: "proof", icon: "shield-check", text: Tr.s.vid_proof }]
                        onPicked: (key) => Video.tune("mode", key)
                    }
                    Label { width: parent.width; text: tab.proof ? Tr.s.vid_proof_text : Tr.s.vid_normal_text; color: Theme.dim; font.pixelSize: 12; lineHeight: 1.15; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                    Segmented {
                        visible: tab.proof
                        cell: (how.width - 10) / 3
                        value: Video.proof
                        options: [{ key: "small", text: Tr.s.vid_proof_small + " 480p" }, { key: "middle", text: Tr.s.vid_proof_middle + " 720p" }, { key: "clear", text: Tr.s.vid_proof_clear + " 1080p" }]
                        onPicked: (key) => Video.tune("proof", key)
                    }
                    VideoLine {
                        visible: !tab.proof
                        z: 1
                        title: Tr.s.vid_size
                        SoundDevice { width: Math.min(262, how.width - 96); height: 34; list: Video.sizes; value: String(Video.height); popup.width: width; popup.x: 0; onPicked: (key) => Video.tune("height", Number(key)) }
                    }
                    VideoLine {
                        visible: !tab.proof
                        title: Tr.s.vid_rate
                        Segmented { cell: 52; value: Video.fps; options: [30, 60, 120].map((n) => ({ key: n, text: String(n) })); onPicked: (key) => Video.tune("fps", key) }
                    }
                    Segmented {
                        visible: !tab.proof
                        cell: (how.width - 12) / 4
                        value: Video.quality
                        options: ["light", "good", "high", "best"].map((one) => ({ key: one, text: Tr.s["vid_q_" + one] }))
                        onPicked: (key) => Video.tune("quality", key)
                    }
                    Label {
                        width: parent.width
                        text: Tr.f("vid_weight", { size: Fmt.size(Video.minute) }) + (Video.hours >= 1 ? ", " + Tr.f("vid_room", { n: Math.floor(Video.hours) }) : "")
                        color: Theme.faint
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                        elide: Text.ElideNone
                    }
                }
            }

            // --- звук ---
            Card {
                width: parent.width
                height: mix.implicitHeight + 32
                padding: 16
                Column {
                    id: mix
                    anchors { left: parent.left; right: parent.right }
                    spacing: 10
                    Label { text: Tr.s.vid_sound; strong: true; font.pixelSize: 15 }
                    MixRow {
                        visible: !Video.together
                        readonly property bool own: Video.goal.kind === "app"
                        part: "game"; icon: own ? "app-window" : "gamepad-2"; tone: Theme.accent
                        title: own ? Video.goal.name : Tr.s.vid_part_game
                        tip: Tr.s.vid_part_game_text
                    }
                    MixRow { part: "desk"; icon: "monitor"; tone: Theme.accent2; title: Video.together ? Tr.s.vid_part_all : Tr.s.vid_part_desk; tip: Video.together ? Tr.s.vid_part_all_text : Tr.s.vid_part_desk_text }
                    MixRow { visible: !Video.together; part: "music"; icon: "music"; tone: Theme.spark; title: Tr.s.vid_part_music; tip: Tr.s.vid_part_music_text }
                    MixRow { part: "mic"; icon: "mic"; tone: Theme.spark2; title: Tr.s.vid_part_mic; tip: Tr.s.vid_part_mic_text }
                }
            }
        }
    }
}
