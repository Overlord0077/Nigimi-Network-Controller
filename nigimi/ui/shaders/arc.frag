#version 440
// Кольцевой индикатор: дорожка, светящаяся дуга и яркая точка на конце.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float value;
    vec2 size;
    float arcWidth;
    float glow;
    vec4 colorA;
    vec4 colorB;
    vec4 track;
};
const float TAU = 6.2831853;

void main() {
    vec2 p = qt_TexCoord0 * size - size * 0.5;
    float R = min(size.x, size.y) * 0.5 - 10.0;
    float r = length(p);
    float px = max(fwidth(r), 0.001);
    const float gap = 0.25;                       // открытая четверть снизу
    float a = atan(p.x, -p.y) / TAU + 0.5;        // 0 внизу, растёт по часовой
    float s = (a - gap * 0.5) / (1.0 - gap);      // 0..1 вдоль дуги
    float w = arcWidth * 0.5;

    float v = clamp(value, 0.0, 1.0);
    // за концами дуги расстояние меряем до самих концов, иначе снизу виден шов
    float startA = (gap * 0.5 - 0.5) * TAU;
    float stopA = (0.5 - gap * 0.5) * TAU;
    float endA = (gap * 0.5 + v * (1.0 - gap) - 0.5) * TAU;
    vec2 tip = vec2(sin(endA), -cos(endA)) * R;
    float toStart = length(p - vec2(sin(startA), -cos(startA)) * R);
    float toStop = length(p - vec2(sin(stopA), -cos(stopA)) * R);
    float dt = length(p - tip);
    float dTrack = s >= 0.0 && s <= 1.0 ? abs(r - R) : min(toStart, toStop);
    float dArc = s >= 0.0 && s <= v ? abs(r - R) : min(toStart, dt);

    vec3 col = mix(colorA.rgb, colorB.rgb, clamp(s, 0.0, 1.0));
    float tr = (1.0 - smoothstep(w - px, w + px, dTrack)) * track.a;
    float ar = (1.0 - smoothstep(w - px, w + px, dArc)) * step(0.002, v);
    vec2 border = size * 0.5 - abs(p);            // к краю элемента свечение гаснет до нуля
    float fade = smoothstep(0.0, 9.0, min(border.x, border.y));
    float gl = exp(-max(dArc - w, 0.0) / 4.5) * glow * step(0.002, v) * fade;
    float tipDot = (1.0 - smoothstep(w * 0.55 - px, w * 0.55 + px, dt)) * step(0.002, v);

    vec3 rgb = track.rgb * tr;
    float al = tr;
    rgb = mix(rgb, col, ar);
    al = max(al, ar);
    rgb += col * gl * (1.0 - ar) * 0.8;
    al = max(al, gl * 0.5);
    rgb = mix(rgb, vec3(1.0), tipDot * 0.92);
    al = max(al, tipDot);
    fragColor = vec4(rgb, al) * qt_Opacity;
}
