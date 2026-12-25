#version 440
// Фон окна: тёмное небо с медленным сиянием и искрами, которые всплывают вверх.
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
float noise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x),
               mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
float fbm(vec2 p) {
    float v = 0.0, a = 0.5;
    for (int i = 0; i < 4; i++) { v += a * noise(p); p = p * 2.02 + 7.3; a *= 0.5; }
    return v;
}

float sparks(vec2 uv, float cell, float speed, float t) {
    uv.y += t * speed;
    vec2 id = floor(uv / cell);
    vec2 f = fract(uv / cell) - 0.5;
    float h = hash(id);
    if (h < 0.72) return 0.0;
    vec2 o = vec2(hash(id + 3.1), hash(id + 9.7)) * 0.7 - 0.35;
    o.x += sin(t * 0.6 + h * 40.0) * 0.08;
    float d = length(f - o) * cell;
    float tw = 0.5 + 0.5 * sin(t * (0.8 + h * 1.6) + h * 60.0);
    return (exp(-d / 1.1) + exp(-d / 5.0) * 0.18) * tw;
}

void main() {
    vec2 uv = qt_TexCoord0 * size;
    vec2 q = (uv - origin) / size.y;
    float t = time * 0.035;

    // у окна два тёмных цвета, а в дальнем углу отсвет третьего: так видна глубина
    vec3 c = mix(base.rgb, far.rgb, smoothstep(0.10, 0.95, dot(qt_TexCoord0, vec2(0.40, 0.60))));
    c += colorC.rgb * exp(-length((qt_TexCoord0 - 1.0) * size / size.y) * 2.4) * (0.060 + 0.030 * power);
    float n1 = fbm(vec2(q.x * 1.6 + t, q.y * 2.2 - t * 0.6));
    float n2 = fbm(vec2(q.x * 1.1 - t * 0.7 + 4.0, q.y * 1.7 + t * 0.5 + n1 * 0.9));
    float veil = smoothstep(0.42, 0.95, n2 + 0.18 * n1);
    float dist = length(q * vec2(0.75, 1.0));
    c += colorB.rgb * veil * (0.165 + 0.075 * power) * smoothstep(1.55, 0.1, dist);
    c += colorA.rgb * smoothstep(0.50, 1.0, n1) * (0.085 + 0.070 * power) * smoothstep(1.4, 0.0, dist);
    c += colorA.rgb * exp(-dist * 3.0) * (0.090 + 0.110 * power);

    vec3 s = mix(colorA.rgb, vec3(1.0), 0.35) * sparks(uv, 74.0, 7.0, time);
    s += mix(colorC.rgb, vec3(1.0), 0.20) * sparks(uv + 311.0, 121.0, 12.0, time) * 0.9;
    c += s * (0.18 + 0.34 * power);

    vec2 v = qt_TexCoord0 - 0.5;
    c *= 1.0 - dot(v, v) * 0.55;
    // дизеринг, чтобы на тёмном не было ступенек
    c += (hash(uv + fract(time)) - 0.5) / 255.0;
    // у карточки в настройках углы скруглены, у окна corner равен нулю
    float edge = length(max(abs(v) * size - size * 0.5 + corner, 0.0)) - corner;
    fragColor = vec4(c, 1.0) * qt_Opacity * (corner > 0.0 ? 1.0 - smoothstep(-2.0, 1.0, edge) : 1.0);
}
