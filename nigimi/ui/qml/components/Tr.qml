pragma Singleton
import QtQuick

// Строки интерфейса. Меняется язык, перечитывается вся таблица, и все надписи обновляются сами.
QtObject {
    readonly property var s: JSON.parse(Lang.json)
    readonly property bool rtl: Lang.rtl

    function f(key, args) {
        var text = s[key] !== undefined ? s[key] : key
        // в арабском чужие слова и числа держим отдельно, иначе «3.0.0-beta.1» перевернётся
        for (var k in args) text = text.split("{" + k + "}").join(rtl ? "\u2068" + args[k] + "\u2069" : args[k])
        return text
    }
}
