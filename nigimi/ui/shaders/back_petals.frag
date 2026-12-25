#version 440
// Лепестки: медленно падают, качаются и переворачиваются.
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

vec3 petals(vec2 uv, float cell, float speed, float seed) {
    uv += seed * 57.0;
    uv.y -= time * speed;
    uv.x += time * speed * 0.35;
    vec2 id = floor(uv / cell);
    float h = hash(id + seed);
    if (h < 0.60) return vec3(0.0);
    float turn = time * (0.35 + h * 0.5) + h * 40.0;
    vec2 o = vec2(hash(id + 3.1), hash(id + 9.7)) * 0.44 - 0.22;
    o.x += sin(turn * 1.3) * 0.13;
    vec2 p = (fract(uv / cell) - 0.5 - o) * cell;
    float a = turn * 0.8, s = sin(a), k = cos(a);
    p = mat2(k, -s, s, k) * p;
    float flip = 0.30 + 0.70 * abs(sin(turn * 0.9));      // лепесток виден то плашмя, то ребром
    float r = cell * (0.055 + 0.035 * hash(id + 1.7));
    p.y /= flip;
    float t = clamp(p.x / r * 0.5 + 0.5, 0.0, 1.0);
    float half_ = r * 0.62 * sqrt(max(t * (1.0 - t) * 4.0, 0.0)) * mix(0.55, 1.12, t);   // к кончику шире
    float d = max(abs(p.y) - half_, abs(p.x) - r);
    float notch = length(vec2(p.x - r * 1.04, p.y)) - r * 0.26;                             // выемка, как у сакуры
    d = max(d, -notch);
    float soft = 1.0 + cell / 90.0;
    float body = 1.0 - smoothstep(-soft, soft, d);
    float kind = hash(id + 6.3);                          // у сакуры каждый пятый это молодой лист
    vec3 tint = kind > 0.80 ? colorC.rgb : mix(colorA.rgb, colorB.rgb, kind * 0.7);
    tint = mix(tint, vec3(1.0), 0.22 * (1.0 - t));
    return tint * (body * (0.40 + 0.35 * flip) + exp(-max(d, 0.0) / (r * 0.55)) * 0.10);
}

void main() {
    vec2 uv = qt_TexCoord0 * size;
    // у окна два тёмных цвета, а в дальнем углу отсвет третьего: так видна глубина
    vec3 c = mix(base.rgb, far.rgb, smoothstep(0.10, 0.95, dot(qt_TexCoord0, vec2(0.40, 0.60))));
    c += colorC.rgb * exp(-length((qt_TexCoord0 - 1.0) * size / size.y) * 2.4) * (0.060 + 0.030 * power);
    float dist = length((uv - origin) / size.y * vec2(0.75, 1.0));
    float veil = noise(uv / 340.0 + vec2(time * 0.03, -time * 0.02));
    c += colorB.rgb * smoothstep(0.30, 1.0, veil) * smoothstep(1.6, 0.2, dist) * (0.13 + 0.06 * power);
    c += colorA.rgb * exp(-dist * 2.8) * (0.095 + 0.10 * power);

    float gain = 0.52 + 0.30 * power;
    c += petals(uv, 210.0, 25.0, 1.0) * gain;
    c += petals(uv, 135.0, 17.0, 4.0) * gain * 0.70;
    c += petals(uv, 82.0, 11.0, 9.0) * gain * 0.42;

    vec2 v = qt_TexCoord0 - 0.5;
    c *= 1.0 - dot(v, v) * 0.55;
    // дизеринг, чтобы на тёмном не было ступенек
    c += (hash(uv + fract(time)) - 0.5) / 255.0;
    // у карточки в настройках углы скруглены, у окна corner равен нулю
    float edge = length(max(abs(v) * size - size * 0.5 + corner, 0.0)) - corner;
    fragColor = vec4(c, 1.0) * qt_Opacity * (corner > 0.0 ? 1.0 - smoothstep(-2.0, 1.0, edge) : 1.0);
}
