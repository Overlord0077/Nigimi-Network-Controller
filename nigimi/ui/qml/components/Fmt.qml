pragma Singleton
import QtQuick

// Числа в понятном виде.
QtObject {
    readonly property string point: Tr.s.decimal_point || ","

    function num(v, digits) { return Number(v).toFixed(digits).replace(".", point) }
    function pair(bytes) {
        var units = [Tr.s.u_b, Tr.s.u_kb, Tr.s.u_mb, Tr.s.u_gb]
        var v = Math.max(0, bytes), i = 0
        while (v >= 1000 && i < 3) { v /= 1024; i++ }
        return [i === 0 ? String(Math.round(v)) : num(v, v < 10 ? 1 : 0), units[i]]
    }
    function size(bytes) { var p = pair(bytes); return p[0] + " " + p[1] }
    function speed(bytes) { var p = pair(bytes); return p[0] + " " + p[1] + Tr.s.u_per_s }
    function limit(bytes) {  // ровные числа без лишнего нуля: «2 МБ/с», а не «2,0 МБ/с»
        var mega = bytes >= 1048576, v = bytes / (mega ? 1048576 : 1024)
        return num(v, v % 1 === 0 ? 0 : 1) + " " + (mega ? Tr.s.u_mb : Tr.s.u_kb) + Tr.s.u_per_s
    }
    function speedPair(bytes) { var p = pair(bytes); return [p[0], p[1] + Tr.s.u_per_s] }
    function percent(v) { return v < 0 ? "–" : Math.round(v) + "%" }
    function ms(v) { return v < 0 ? "–" : String(Math.round(v)) }
    function clock(seconds) {
        var s = Math.max(0, Math.floor(seconds)), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60
        var pad = function (n) { return n < 10 ? "0" + n : n }
        return h > 0 ? h + ":" + pad(m) + ":" + pad(s % 60) : m + ":" + pad(s % 60)
    }
}
