#version 440
// Угли: снизу жар, над ним летят искры.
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

float ember(vec2 uv, float cell, float speed, float seed) {
    uv.x += sin(uv.y / 90.0 + time * 0.7 + seed) * 13.0;
    uv.y += time * speed;
    vec2 id = floor(uv / cell + seed);
    float h = hash(id + seed);
    if (h < 0.60) return 0.0;
    vec2 o = vec2(hash(id + 3.1), hash(id + 9.7)) * 0.6 - 0.3;
    vec2 f = (fract(uv / cell + seed) - 0.5 - o) * cell;
    f.y *= 0.55;                                          // искра вытянута вверх
    float d = length(f);
    float blink = 0.45 + 0.55 * sin(time * (2.0 + h * 5.0) + h * 80.0);
    return (exp(-d / 0.95) + exp(-d / 5.5) * 0.20) * blink;
}

void main() {
    vec2 uv = qt_TexCoord0 * size;
    // у окна два тёмных цвета, а в дальнем углу отсвет третьего: так видна глубина
    vec3 c = mix(base.rgb, far.rgb, smoothstep(0.10, 0.95, dot(qt_TexCoord0, vec2(0.40, 0.60))));
    c += colorC.rgb * exp(-length((qt_TexCoord0 - 1.0) * size / size.y) * 2.4) * (0.060 + 0.030 * power);
    float dist = length((uv - origin) / size.y * vec2(0.75, 1.0));
    float up = 1.0 - qt_TexCoord0.y;                      // 0 у нижнего края
    vec2 w = vec2(uv.x / 170.0, uv.y / 120.0 + time * 0.42);
    float smoke = noise(w) * 0.6 + noise(w * 2.1 + 5.0) * 0.4;
    float heat = exp(-up * (3.6 - 0.9 * power)) * smoothstep(0.18, 0.95, smoke + 0.32 - up * 0.45);
    // белый жар похож на туман, поэтому у светлых тем он берёт два других цвета и тлеет слабее
    float pale = min(colorA.r, min(colorA.g, colorA.b)) / max(colorA.r, max(colorA.g, colorA.b));
    pale = smoothstep(0.55, 0.95, pale);
    vec3 fire = mix(colorA.rgb, mix(colorB.rgb, colorC.rgb, 0.35), pale);
    c += mix(fire, colorB.rgb, smoothstep(0.0, 0.42, up)) * heat * (0.34 + 0.20 * power) * (1.0 - 0.35 * pale);
    c += colorA.rgb * exp(-dist * 3.0) * (0.07 + 0.09 * power);

    float rise = 0.35 + 0.65 * exp(-up * 1.7);            // чем выше, тем меньше искр
    vec3 s = mix(mix(colorB.rgb, colorA.rgb, 0.7), vec3(1.0), 0.25) * (ember(uv, 58.0, 46.0, 1.0) + ember(uv, 91.0, 68.0, 5.0) * 1.15);
    s += mix(colorC.rgb, vec3(1.0), 0.15) * ember(uv, 37.0, 27.0, 9.0) * 0.75;
    c += s * rise * (0.50 + 0.35 * power);

    vec2 v = qt_TexCoord0 - 0.5;
    c *= 1.0 - dot(v, v) * 0.55;
    // дизеринг, чтобы на тёмном не было ступенек
    c += (hash(uv + fract(time)) - 0.5) / 255.0;
    // у карточки в настройках углы скруглены, у окна corner равен нулю
    float edge = length(max(abs(v) * size - size * 0.5 + corner, 0.0)) - corner;
    fragColor = vec4(c, 1.0) * qt_Opacity * (corner > 0.0 ? 1.0 - smoothstep(-2.0, 1.0, edge) : 1.0);
}
