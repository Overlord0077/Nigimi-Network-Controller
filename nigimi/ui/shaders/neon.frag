#version 440
// Неоновая рамка: скруглённый прямоугольник с градиентной линией,
// наружным и внутренним свечением и бегущим бликом по контуру.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float time;
    vec2 size;
    float pad;
    float radius;
    float stroke;
    float glow;
    float spread;
    float inner;
    float sweep;
    float lineAlpha;
    vec4 colorA;
    vec4 colorB;
    vec4 fillA;
    vec4 fillB;
};

float sdRound(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + r;
    return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r;
}

void main() {
    vec2 p = qt_TexCoord0 * size - size * 0.5;
    vec2 b = max(size * 0.5 - pad, vec2(0.5));
    float d = sdRound(p, b, min(radius, min(b.x, b.y)));
    float px = max(fwidth(d), 0.001);

    float diag = clamp((p.x / b.x) * 0.35 + (p.y / b.y) * 0.15 + 0.5, 0.0, 1.0);
    vec3 line = mix(colorA.rgb, colorB.rgb, diag);

    // бегущий блик: два хвоста, идущих по контуру навстречу взгляду
    float ang = atan(p.y / b.y, p.x / b.x) / 6.2831853 + 0.5;
    float t1 = fract(ang - time * 0.11);
    float t2 = fract(ang - time * 0.11 + 0.5);
    // хвост длинный, а передний край мягкий, без ступеньки
    float run = (pow(t1, 14.0) * smoothstep(1.0, 0.955, t1) + pow(t2, 14.0) * smoothstep(1.0, 0.955, t2)) * 1.5 * sweep;

    float inside = 1.0 - smoothstep(-px, px, d);
    float border = (1.0 - smoothstep(0.0, px, abs(d + stroke * 0.5) - stroke * 0.5)) * lineAlpha;
    border = min(border * (1.0 + run * 1.2), 1.6);

    float od = max(d, 0.0);
    float outer = d > 0.0 ? (exp(-od / spread) * 0.62 + exp(-od / (spread * 0.32)) * 0.38) : 0.0;
    outer *= smoothstep(0.0, 1.0, clamp((pad - od) / max(pad * 0.6, 1.0), 0.0, 1.0));
    outer *= glow * (1.0 + run * 1.6);
    float innerGlow = d < 0.0 ? exp(d / (spread * 0.9)) * inner * (1.0 + run) : 0.0;

    vec4 fill = mix(fillA, fillB, clamp(p.y / (b.y * 2.0) + 0.5, 0.0, 1.0));
    vec3 rgb = fill.rgb * fill.a * inside;
    float a = fill.a * inside;

    rgb += line * innerGlow * inside;
    a = max(a, innerGlow * 0.6 * inside);

    vec3 hot = mix(line, vec3(1.0), clamp(run * 0.55, 0.0, 0.7));
    float bl = clamp(border, 0.0, 1.0);
    rgb = mix(rgb, hot * max(border, bl), bl);
    a = max(a, bl);

    rgb += line * outer;
    a = max(a, outer * 0.55);

    fragColor = vec4(rgb, clamp(a, 0.0, 1.0)) * qt_Opacity;
}
