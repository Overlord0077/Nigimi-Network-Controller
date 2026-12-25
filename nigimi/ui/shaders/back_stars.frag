#version 440
// Полёт сквозь звёзды: шесть слоёв летят навстречу, в бою быстрее.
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

void main() {
    vec2 uv = qt_TexCoord0 * size;
    vec2 q = (uv - origin) / size.y;
    // у окна два тёмных цвета, а в дальнем углу отсвет третьего: так видна глубина
    vec3 c = mix(base.rgb, far.rgb, smoothstep(0.10, 0.95, dot(qt_TexCoord0, vec2(0.40, 0.60))));
    c += colorC.rgb * exp(-length((qt_TexCoord0 - 1.0) * size / size.y) * 2.4) * (0.060 + 0.030 * power);
    float dist = length(q);
    float cloud = noise(q * 2.3 + time * 0.012) * 0.6 + noise(q * 5.1 - time * 0.017) * 0.4;
    c += colorB.rgb * smoothstep(0.35, 0.95, cloud) * smoothstep(1.5, 0.0, dist) * (0.15 + 0.07 * power);
    c += colorA.rgb * exp(-dist * 3.4) * (0.08 + 0.10 * power);

    vec2 out2 = q / max(dist, 0.001);
    for (int i = 0; i < 6; i++) {
        float near = fract(float(i) / 6.0 + time * (0.022 + 0.030 * power));   // 0 далеко, 1 пролетела мимо
        float zoom = mix(15.0, 1.1, near);
        vec2 p = q * zoom + float(i) * 17.3;
        vec2 id = floor(p);
        float h = hash(id + float(i) * 7.7);
        if (h < 0.55) continue;
        vec2 o = vec2(hash(id + 2.1), hash(id + 8.4)) * 0.5 - 0.25;
        vec2 f = (fract(p) - 0.5 - o) / zoom * size.y;                        // снова в точках экрана
        float along = dot(f, out2), across = length(f - out2 * along);
        float tail = 1.0 + near * (5.0 + 16.0 * power);                       // чем ближе, тем длиннее след
        float d = length(vec2(along / tail, across));
        float bright = near * near * smoothstep(1.0, 0.82, near) + 0.10;
        float star = exp(-d / (0.55 + near * 0.55)) + exp(-d / 3.4) * 0.14;
        float kind = hash(id + 5.5);
        vec3 tint = kind < 0.45 ? colorA.rgb : (kind < 0.75 ? colorB.rgb : colorC.rgb);
        c += mix(tint, vec3(1.0), 0.42) * star * bright * 0.90;
    }

    vec2 v = qt_TexCoord0 - 0.5;
    c *= 1.0 - dot(v, v) * 0.55;
    // дизеринг, чтобы на тёмном не было ступенек
    c += (hash(uv + fract(time)) - 0.5) / 255.0;
    // у карточки в настройках углы скруглены, у окна corner равен нулю
    float edge = length(max(abs(v) * size - size * 0.5 + corner, 0.0)) - corner;
    fragColor = vec4(c, 1.0) * qt_Opacity * (corner > 0.0 ? 1.0 - smoothstep(-2.0, 1.0, edge) : 1.0);
}
