#version 440
// Неоновая сетка до горизонта, над ней полосатое солнце.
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

float line(float x, float w) {                            // ровная линия сетки при любом удалении
    float f = abs(fract(x - 0.5) - 0.5), px = fwidth(x);
    return (1.0 - smoothstep(w, w + px * 1.5, f)) * (1.0 - smoothstep(0.22, 0.75, px));
}

void main() {
    vec2 uv = qt_TexCoord0 * size;
    // у окна два тёмных цвета, а в дальнем углу отсвет третьего: так видна глубина
    vec3 c = mix(base.rgb, far.rgb, smoothstep(0.10, 0.95, dot(qt_TexCoord0, vec2(0.40, 0.60))));
    c += colorC.rgb * exp(-length((qt_TexCoord0 - 1.0) * size / size.y) * 2.4) * (0.060 + 0.030 * power);
    float sky = 0.60;                                     // где горизонт
    vec2 q = vec2((uv.x - origin.x) / size.y, qt_TexCoord0.y - sky);

    if (q.y > 0.0) {
        float z = 0.16 / (q.y + 0.012);
        vec2 g = vec2(q.x * z * 5.2, z * 3.1 + time * (0.30 + 0.45 * power));
        float l = max(line(g.x, 0.012), line(g.y, 0.016));
        float near = smoothstep(0.0, 0.36, q.y);
        c += mix(colorB.rgb, colorA.rgb, near) * l * (0.10 + 0.22 * near) * (1.0 + 0.5 * power);
        c += colorB.rgb * exp(-q.y * 9.0) * 0.16;
    } else {
        float d = length(vec2(q.x, q.y + 0.13)) - 0.24;
        float cut = q.y + 0.13;                           // ниже середины солнце режут полосы
        float band = cut > 0.0 ? smoothstep(0.36, 0.44, abs(fract(cut * 26.0 - time * 0.12) - 0.5) + 0.16 - cut * 0.6) : 1.0;
        float sun = (1.0 - smoothstep(-0.004, 0.004, d)) * band;
        c += mix(colorB.rgb, colorC.rgb, clamp(0.5 - cut * 2.2, 0.0, 1.0)) * sun * (0.22 + 0.10 * power);
        c += colorB.rgb * exp(-max(d, 0.0) * 5.5) * (0.12 + 0.07 * power);
        vec2 id = floor(uv / 46.0);
        float h = hash(id);
        if (h > 0.70) {
            vec2 f = (fract(uv / 46.0) - 0.5 - (vec2(hash(id + 3.0), hash(id + 7.0)) * 0.7 - 0.35)) * 46.0;
            c += vec3(0.8, 0.88, 1.0) * exp(-length(f) / 0.8) * (0.25 + 0.25 * sin(time * (0.7 + h) + h * 50.0)) * smoothstep(0.0, 0.05, d);
        }
    }
    c += mix(colorA.rgb, vec3(1.0), 0.3) * exp(-abs(q.y) * size.y / 1.6) * 0.22 * exp(-abs(q.x) * 0.8);

    vec2 v = qt_TexCoord0 - 0.5;
    c *= 1.0 - dot(v, v) * 0.55;
    // дизеринг, чтобы на тёмном не было ступенек
    c += (hash(uv + fract(time)) - 0.5) / 255.0;
    // у карточки в настройках углы скруглены, у окна corner равен нулю
    float edge = length(max(abs(v) * size - size * 0.5 + corner, 0.0)) - corner;
    fragColor = vec4(c, 1.0) * qt_Opacity * (corner > 0.0 ? 1.0 - smoothstep(-2.0, 1.0, edge) : 1.0);
}
