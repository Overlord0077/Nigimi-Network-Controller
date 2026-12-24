import QtQuick

// Монитор и открытый системный блок. Каждая часть светится цветом своей оценки.
Item {
    id: root
    property var scores: ({})
    property string picked: ""
    property string stage: ""
    property bool scanning: false
    property bool live: false  // оценки уже есть: части можно щёлкать
    property int sticks: 2
    signal chosen(string key)
    readonly property color frame: Theme.mix(Theme.lineHi, Theme.accent, 0.25)

    LayoutMirroring.enabled: false
    LayoutMirroring.childrenInherit: true

    Item {
        id: desk
        width: 566
        height: 312
        anchors.centerIn: parent
        scale: Math.min(root.width / width, root.height / height)

        // --- монитор, на нём Windows ------------------------------------------------------------
        PcSpot {
            key: "screen"; scene: root
            x: 0; y: 28; width: 250; height: 150; radius: 9
            pillX: 8; pillY: 8
            Rectangle { anchors { fill: parent; margins: 6 } radius: 5; color: "#8005070d"; border.width: 1; border.color: Theme.alpha(Theme.lineHi, 0.5) }
        }
        Rectangle { x: 113; y: 180; width: 24; height: 20; color: Theme.alpha(root.frame, 0.35) }
        Rectangle { x: 76; y: 199; width: 98; height: 7; radius: 3.5; color: Theme.alpha(root.frame, 0.35); border.width: 1; border.color: Theme.alpha(root.frame, 0.8) }
        PcSpot {
            id: windows
            key: "system"; scene: root
            x: 89; y: 62; width: 72; height: 72; radius: 12
            pillX: (width - 26) / 2; pillY: height + 4
            Grid {
                anchors.centerIn: parent
                columns: 2
                spacing: 4
                Repeater { model: 4; Rectangle { width: 18; height: 18; radius: 2; color: Theme.alpha(windows.tone, 0.72) } }
            }
        }

        // --- сеть: роутер и провод к системному блоку ---------------------------------------------
        Rectangle { x: 90; y: 271; width: 208; height: 2; color: Theme.alpha(router.tone, 0.45) }
        Repeater {  // бегущие огоньки по проводу
            model: 3
            Rectangle {
                required property int index
                x: 90 + ((Clock.time * 46 + index * 69) % 208); y: 270; width: 8; height: 4; radius: 2
                color: router.tone
                opacity: 0.85
            }
        }
        PcSpot {
            id: router
            key: "net"; scene: root
            x: 14; y: 247; width: 76; height: 48; radius: 10
            pillX: width - 32; pillY: 15
            Icon { x: 11; anchors.verticalCenter: parent.verticalCenter; name: "router"; size: 25; color: router.tone }
        }

        // --- системный блок -------------------------------------------------------------------------
        Rectangle { x: 294; y: 0; width: 272; height: 304; radius: 14; color: "#7a070911"; border.width: 1.5; border.color: Theme.alpha(root.frame, 0.9) }
        Rectangle { x: 314; y: 304; width: 34; height: 7; radius: 3; color: Theme.alpha(root.frame, 0.6) }
        Rectangle { x: 512; y: 304; width: 34; height: 7; radius: 3; color: Theme.alpha(root.frame, 0.6) }

        PcSpot {  // материнская плата держит остальное
            id: board
            key: "board"; scene: root
            x: 306; y: 14; width: 182; height: 218; radius: 8
            pillX: width - 34; pillY: height - 25
            Repeater {  // дорожки
                model: [[8, 30, 14, 1], [8, 36, 10, 1], [8, 88, 1, 18], [13, 88, 1, 18], [106, 92, 60, 1], [106, 97, 44, 1], [14, 188, 104, 5], [14, 201, 78, 5]]
                Rectangle { required property var modelData; x: modelData[0]; y: modelData[1]; width: modelData[2]; height: modelData[3]; radius: 1; color: Theme.alpha(board.tone, 0.38) }
            }
        }
        PcSpot {
            id: cpu
            key: "cpu"; scene: root
            x: 326; y: 28; width: 74; height: 74; radius: 10
            PcFan { anchors { fill: parent; margins: 5 } tone: cpu.tone; pace: root.scanning ? 420 : 90 }
        }
        PcSpot {
            id: ram
            key: "ram"; scene: root
            x: 412; y: 26; width: 62; height: 78; radius: 7
            pillY: height - 23
            Row {
                anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 7 }
                spacing: 5
                Repeater {
                    model: 4
                    Rectangle {
                        required property int index
                        // две планки ставят через одну
                        readonly property bool taken: root.sticks >= 3 ? index < root.sticks : (root.sticks === 2 ? index % 2 === 1 : index === 1)
                        width: 8; height: 46; radius: 2
                        color: Theme.alpha(ram.tone, taken ? 0.72 : 0.08)
                        border.width: 1
                        border.color: Theme.alpha(ram.tone, taken ? 0.9 : 0.35)
                    }
                }
            }
        }
        PcSpot {
            id: disk
            key: "disk"; scene: root
            x: 326; y: 110; width: 116; height: 22; radius: 5
            pillX: width - 32; pillY: 2
            Row {
                anchors { left: parent.left; leftMargin: 7; verticalCenter: parent.verticalCenter }
                spacing: 4
                Repeater { model: 3; Rectangle { width: 18; height: 11; radius: 2; color: Theme.alpha(disk.tone, 0.5) } }
            }
        }
        PcSpot {
            id: gpu
            key: "gpu"; scene: root
            x: 312; y: 142; width: 192; height: 54; radius: 8
            Row {
                anchors.centerIn: parent
                spacing: 50
                PcFan { width: 44; height: 44; tone: gpu.tone; pace: root.scanning ? 340 : 70 }
                PcFan { width: 44; height: 44; tone: gpu.tone; pace: root.scanning ? 340 : 70 }
            }
        }
        PcSpot {
            id: cool
            key: "cool"; scene: root
            x: 512; y: 14; width: 44; height: 218; radius: 9
            Column {
                anchors.centerIn: parent
                spacing: 32
                PcFan { width: 36; height: 36; tone: cool.tone; pace: 110 }
                PcFan { width: 36; height: 36; tone: cool.tone; pace: 110 }
                PcFan { width: 36; height: 36; tone: cool.tone; pace: 110 }
            }
            pillY: 67
        }
        Rectangle {  // блок питания: Windows о нём ничего не знает
            x: 306; y: 244; width: 250; height: 48; radius: 7
            color: Theme.alpha(Theme.lineHi, 0.10)
            border.width: 1
            border.color: Theme.alpha(Theme.lineHi, 0.7)
            Row {
                anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
                spacing: 10
                Icon { anchors.verticalCenter: parent.verticalCenter; name: "plug-zap"; size: 18; color: Theme.faint }
                Label { width: 196; text: Tr.s.pc_power; font.pixelSize: 11; color: Theme.faint }
            }
        }

        // --- луч осмотра -----------------------------------------------------------------------------
        Rectangle {
            visible: root.scanning
            readonly property real way: (Clock.time * 0.42) % 2
            x: -4; width: 574; height: 2
            y: 304 * (way > 1 ? 2 - way : way)
            color: Theme.accent
            Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.top } height: 26; gradient: Gradient { GradientStop { position: 0; color: "transparent" } GradientStop { position: 1; color: Theme.alpha(Theme.accent, 0.22) } } }
        }
    }
}
