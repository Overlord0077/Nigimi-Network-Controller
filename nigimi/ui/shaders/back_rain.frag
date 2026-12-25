#version 440
// Неоновый дождь: косые струи в три слоя и дымка у земли.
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

float drops(vec2 uv, float wide, float tall, float speed, float seed) {
    uv.x += uv.y * 0.10;
    float col = floor(uv.x / wide);
    float h = hash(vec2(col, seed));
    float y = uv.y - time * speed * (0.75 + 0.5 * h) + h * 977.0;
    float row = floor(y / tall);
    float k = hash(vec2(col + seed, row));
    if (k < 0.62) return 0.0;
    float along = fract(y / tall);                       // 0 хвост, 1 капля
    float len = 0.22 + 0.36 * hash(vec2(row, col + 3.0));
    float body = smoothstep(0.96 - len, 0.955, along) * smoothstep(0.970, 0.958, along);
    float x = (fract(uv.x / wide) - 0.5) * wide - (k - 0.8) * wide * 0.8;
    return body * body * (exp(-abs(x) / 0.65) + exp(-abs(x) / 3.2) * 0.22);
}

void main() {
    vec2 uv = qt_TexCoord0 * size;
    // у окна два тёмных цвета, а в дальнем углу отсвет третьего: так видна глубина
    vec3 c = mix(base.rgb, far.rgb, smoothstep(0.10, 0.95, dot(qt_TexCoord0, vec2(0.40, 0.60))));
    c += colorC.rgb * exp(-length((qt_TexCoord0 - 1.0) * size / size.y) * 2.4) * (0.060 + 0.030 * power);
    float dist = length((uv - origin) / size.y * vec2(0.75, 1.0));
    float low = qt_TexCoord0.y;
    float mist = noise(vec2(uv.x / 260.0 + time * 0.05, uv.y / 150.0 - time * 0.03));
    c += colorB.rgb * smoothstep(0.35, 1.0, low) * (0.08 + 0.13 * mist) * (1.0 + 0.4 * power);
    c += colorA.rgb * exp(-dist * 2.6) * (0.085 + 0.09 * power);

    float gain = 0.30 + 0.22 * power;
    c += colorA.rgb * drops(uv, 23.0, 330.0, 330.0, 1.0) * gain * 1.25;
    c += colorC.rgb * drops(uv + 91.0, 15.0, 230.0, 215.0, 7.0) * gain * 0.70;
    c += colorB.rgb * drops(uv + 47.0, 10.0, 150.0, 130.0, 13.0) * gain * 0.60;

    vec2 v = qt_TexCoord0 - 0.5;
    c *= 1.0 - dot(v, v) * 0.55;
    // дизеринг, чтобы на тёмном не было ступенек
    c += (hash(uv + fract(time)) - 0.5) / 255.0;
    // у карточки в настройках углы скруглены, у окна corner равен нулю
    float edge = length(max(abs(v) * size - size * 0.5 + corner, 0.0)) - corner;
    fragColor = vec4(c, 1.0) * qt_Opacity * (corner > 0.0 ? 1.0 - smoothstep(-2.0, 1.0, edge) : 1.0);
}
