pragma Singleton
import QtQuick

// Строки интерфейса. Меняется язык, перечитывается вся таблица, и все надписи обновляются сами.
QtObject {
    readonly property var s: JSON.parse(Lang.json)
    readonly property bool rtl: Lang.rtl

    function f(key, args) {
        var text = s[key] !== undefined ? s[key] : key
        for (var k in args) text = text.split("{" + k + "}").join(args[k])
        return text
    }
}
