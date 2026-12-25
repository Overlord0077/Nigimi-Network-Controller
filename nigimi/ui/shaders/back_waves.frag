#version 440
// Волны: светящиеся нити дышат, как звук в проигрывателе.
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

void main() {
    vec2 uv = qt_TexCoord0 * size;
    // у окна два тёмных цвета, а в дальнем углу отсвет третьего: так видна глубина
    vec3 c = mix(base.rgb, far.rgb, smoothstep(0.10, 0.95, dot(qt_TexCoord0, vec2(0.40, 0.60))));
    c += colorC.rgb * exp(-length((qt_TexCoord0 - 1.0) * size / size.y) * 2.4) * (0.060 + 0.030 * power);
    float dist = length((uv - origin) / size.y * vec2(0.75, 1.0));
    c += colorB.rgb * exp(-dist * 1.7) * (0.075 + 0.05 * power);
    c += colorA.rgb * exp(-dist * 3.4) * (0.070 + 0.09 * power);

    float x = uv.x / 420.0, t = time * (0.22 + 0.20 * power);
    float middle = size.y * 0.60;
    float swell = 0.55 + 0.45 * sin(x * 0.9 - t * 0.8);        // где-то волна выше, где-то почти ровная
    for (int i = 0; i < 9; i++) {
        float k = float(i) / 8.0;
        float y = sin(x * 1.7 + t * 1.1 + k * 1.9) * 0.52 + sin(x * 3.1 - t * 1.7 + k * 3.1) * 0.30 + sin(x * 5.3 + t * 2.3 + k * 4.7) * 0.13;
        float slope = (cos(x * 1.7 + t * 1.1 + k * 1.9) * 0.88 + cos(x * 3.1 - t * 1.7 + k * 3.1) * 0.93) / 420.0;
        float high = size.y * (0.10 + 0.13 * k) * swell * (1.0 + 0.35 * power);
        float d = abs(uv.y - middle - (k - 0.5) * size.y * 0.13 - y * high) / sqrt(1.0 + slope * slope * high * high);
        vec3 tint = k < 0.5 ? mix(colorA.rgb, colorB.rgb, k * 2.0) : mix(colorB.rgb, colorC.rgb, k * 2.0 - 1.0);
        float bright = mix(0.34, 0.17, k) * (1.0 + 0.5 * power);
        c += tint * (exp(-d / 1.05) * bright + exp(-d / 15.0) * bright * 0.18);
    }

    vec2 v = qt_TexCoord0 - 0.5;
    c *= 1.0 - dot(v, v) * 0.55;
    // дизеринг, чтобы на тёмном не было ступенек
    c += (hash(uv + fract(time)) - 0.5) / 255.0;
    // у карточки в настройках углы скруглены, у окна corner равен нулю
    float edge = length(max(abs(v) * size - size * 0.5 + corner, 0.0)) - corner;
    fragColor = vec4(c, 1.0) * qt_Opacity * (corner > 0.0 ? 1.0 - smoothstep(-2.0, 1.0, edge) : 1.0);
}
