#version 440
// Руны: столбцы знаков осыпаются сверху вниз.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float time;
    vec2 size;
    float power;
    vec2 origin;
    vec4 colorA;
    vec4 colorB;
    vec4 base;
    float corner;
    vec4 colorC;
    vec4 far;
};

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }

float seg(vec2 p, vec2 a, vec2 b) {
    vec2 pa = p - a, ba = b - a;
    return length(pa - ba * clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0));
}

float rune(vec2 q, float id) {                            // те же знаки, что на магическом круге
    float h1 = hash(vec2(id, 1.0)), h2 = hash(vec2(id, 17.0)), h3 = hash(vec2(id, 43.0)), h4 = hash(vec2(id, 71.0));
    float d = seg(q, vec2(-0.28, -0.86), vec2(-0.28, 0.86));
    if (h1 > 0.35) d = min(d, seg(q, vec2(-0.28, 0.86), vec2(0.34, 0.30)));
    if (h2 > 0.50) d = min(d, seg(q, vec2(-0.28, 0.18), vec2(0.34, -0.36)));
    if (h3 > 0.62) d = min(d, seg(q, vec2(0.34, -0.86), vec2(0.34, 0.30)));
    if (h4 > 0.60) d = min(d, seg(q, vec2(0.34, 0.30), vec2(-0.28, -0.20)));
    if (h1 <= 0.35) d = min(d, seg(q, vec2(-0.28, 0.30), vec2(0.34, 0.86)));
    return d;
}

vec3 fall(vec2 uv, vec2 cell, float speed, float seed) {
    vec2 id = floor(uv / cell);
    float h = hash(vec2(id.x, seed));
    if (h < 0.42) return vec3(0.0);                       // часть столбцов пустая, так легче для глаз
    float rows = 30.0 + floor(h * 22.0);
    float head = time * speed * (0.6 + 0.8 * hash(vec2(seed, id.x))) + h * 400.0;
    float back = mod(head - id.y, rows);                  // сколько знаков позади головы
    float trail = exp(-back / 6.0);
    if (trail < 0.02) return vec3(0.0);
    float swap = floor(time * 0.7 + hash(id) * 9.0);      // знаки иногда меняются
    vec2 q = (fract(uv / cell) - 0.5) * vec2(2.0, -2.0) / vec2(0.62 * cell.y / cell.x, 0.72);
    q.x *= cell.x / cell.y * 1.6;
    float d = rune(q, hash(id + swap) * 97.0) * cell.y * 0.36;
    float ink = 1.0 - smoothstep(0.45, 1.35, d);
    float first = exp(-back / 0.7);
    return mix(mix(colorB.rgb, colorA.rgb, trail), mix(colorC.rgb, vec3(1.0), 0.25), first * 0.85) * (ink + exp(-d / 3.0) * 0.16) * trail;
}

void main() {
    vec2 uv = qt_TexCoord0 * size;
    // у окна два тёмных цвета, а в дальнем углу отсвет третьего: так видна глубина
    vec3 c = mix(base.rgb, far.rgb, smoothstep(0.10, 0.95, dot(qt_TexCoord0, vec2(0.40, 0.60))));
    c += colorC.rgb * exp(-length((qt_TexCoord0 - 1.0) * size / size.y) * 2.4) * (0.060 + 0.030 * power);
    float dist = length((uv - origin) / size.y * vec2(0.75, 1.0));
    c += colorB.rgb * exp(-dist * 1.6) * (0.085 + 0.05 * power);
    c += colorA.rgb * exp(-dist * 3.2) * (0.080 + 0.10 * power);
    float gain = 0.34 + 0.24 * power;
    c += fall(uv, vec2(22.0, 26.0), 5.5, 3.0) * gain;
    c += fall(uv + 11.0, vec2(15.0, 18.0), 3.6, 8.0) * gain * 0.42;

    vec2 v = qt_TexCoord0 - 0.5;
    c *= 1.0 - dot(v, v) * 0.55;
    // дизеринг, чтобы на тёмном не было ступенек
    c += (hash(uv + fract(time)) - 0.5) / 255.0;
    // у карточки в настройках углы скруглены, у окна corner равен нулю
    float edge = length(max(abs(v) * size - size * 0.5 + corner, 0.0)) - corner;
    fragColor = vec4(c, 1.0) * qt_Opacity * (corner > 0.0 ? 1.0 - smoothstep(-2.0, 1.0, edge) : 1.0);
}
