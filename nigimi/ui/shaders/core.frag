#version 440
// Магический круг: главный переключатель игрового режима.
// Всё считается формулами, поэтому линии остаются чёткими при любом масштабе.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float time;
    vec2 size;
    float power;
    float hover;
    float press;
    float pulse;
    float spin;
    float scaleR;
    vec4 colorA;
    vec4 colorB;
    vec4 colorOn;
    vec4 colorC;
    vec4 base;
};

const float TAU = 6.2831853;

float hash(float n) { return fract(sin(n * 91.3458) * 47453.5453); }
float hash2(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }

float noise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash2(i), hash2(i + vec2(1, 0)), f.x),
               mix(hash2(i + vec2(0, 1)), hash2(i + vec2(1, 1)), f.x), f.y);
}
float fbm(vec2 p) {
    float v = 0.0, a = 0.5;
    for (int i = 0; i < 4; i++) { v += a * noise(p); p = p * 2.03 + 11.7; a *= 0.5; }
    return v;
}

float seg(vec2 p, vec2 a, vec2 b) {
    vec2 pa = p - a, ba = b - a;
    float h = clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0);
    return length(pa - ba * h);
}
mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }

// яркость неоновой нити: белый стержень + мягкий ореол
vec3 tube(float d, float w, float px, vec3 col, float power) {
    float coreLine = 1.0 - smoothstep(w, w + px, d);
    float halo = exp(-max(d - w, 0.0) / 0.012) * 0.42 + exp(-max(d - w, 0.0) / 0.045) * 0.16;
    return col * (coreLine * 0.95 + halo * power) + vec3(coreLine * 0.22 * power);
}

float rune(vec2 q, float id) {
    float h1 = hash(id + 1.0), h2 = hash(id + 17.0), h3 = hash(id + 43.0), h4 = hash(id + 71.0);
    float d = seg(q, vec2(-0.28, -0.86), vec2(-0.28, 0.86));
    if (h1 > 0.35) d = min(d, seg(q, vec2(-0.28, 0.86), vec2(0.34, 0.30)));
    if (h2 > 0.50) d = min(d, seg(q, vec2(-0.28, 0.18), vec2(0.34, -0.36)));
    if (h3 > 0.62) d = min(d, seg(q, vec2(0.34, -0.86), vec2(0.34, 0.30)));
    if (h4 > 0.60) d = min(d, seg(q, vec2(0.34, 0.30), vec2(-0.28, -0.20)));
    if (h1 <= 0.35) d = min(d, seg(q, vec2(-0.28, 0.30), vec2(0.34, 0.86)));
    return d;
}

void main() {
    float R = min(size.x, size.y) * 0.5 * scaleR;
    vec2 p = (qt_TexCoord0 * size - size * 0.5) / R;
    float r = length(p);
    float px = 1.2 / R * max(fwidth(r) * R, 0.35);
    px = max(fwidth(r) * 1.25, 0.0008);

    vec3 A = mix(colorA.rgb, colorOn.rgb, power * 0.75);
    vec3 B = mix(colorB.rgb, mix(colorB.rgb, colorOn.rgb, 0.45), power);
    vec3 C = mix(colorC.rgb, colorOn.rgb, power * 0.35);
    float gain = 0.62 + 0.38 * power + 0.28 * hover;
    float halo = 0.55 + 0.75 * power + 0.55 * hover;
    float ang = atan(p.y, p.x);
    vec3 c = vec3(0.0);

    // внешние кольца
    c += tube(abs(r - 0.965), 0.0032, px, A, halo) * gain;
    c += tube(abs(r - 0.835), 0.0018, px, A, halo * 0.7) * gain * 0.75;

    // пояс рун
    float bandMid = 0.900, bandH = 0.040;
    if (abs(r - bandMid) < 0.075) {
        const float N = 36.0;
        float a = ang + spin * 0.10;
        float cell = a / TAU * N;
        float id = floor(cell);
        float u = (fract(cell) - 0.5) * TAU / N * bandMid / bandH;
        float v = -(r - bandMid) / bandH;
        float d = rune(vec2(u, v), mod(id, N)) * bandH;
        float tw = 0.62 + 0.38 * sin(time * 1.1 + id * 2.4);
        c += tube(d, 0.0030, px, A, halo * 0.8) * gain * mix(0.55, 1.0, tw * (0.45 + power * 0.55));
    }

    // деления
    if (r > 0.755 && r < 0.835) {
        const float M = 96.0;
        float a = ang - spin * 0.16;
        float cell = a / TAU * M;
        float id = floor(cell);
        float da = abs(fract(cell) - 0.5) * TAU / M * r;
        float big = step(0.5, 1.0 - min(mod(id, 8.0), 1.0));
        float r0 = mix(0.800, 0.775, big);
        float dr = max(max(r0 - r, r - 0.818), 0.0);
        float d = length(vec2(da, dr));
        c += tube(d, mix(0.0011, 0.0022, big), px, mix(A, C, big), halo * 0.5) * gain * mix(0.35, 0.95, big);
    }

    // восьмиконечная звезда и малые круги на вершинах
    {
        vec2 q = rot(-spin * 0.07) * p;
        float ds = 9.0, dc = 9.0, dd = 9.0;
        for (int i = 0; i < 8; i++) {
            float a0 = TAU * float(i) / 8.0;
            float a1 = TAU * float(i + 3) / 8.0;
            vec2 v0 = vec2(cos(a0), sin(a0)) * 0.735;
            vec2 v1 = vec2(cos(a1), sin(a1)) * 0.735;
            ds = min(ds, seg(q, v0, v1));
            float l = length(q - v0);
            dc = min(dc, abs(l - 0.044));
            dd = min(dd, l);
        }
        float hole = smoothstep(0.44, 0.50, r);
        float inCircle = smoothstep(0.040, 0.050, dd);
        c += tube(ds, 0.0014, px, B, halo * 0.55) * gain * 0.62 * hole * inCircle;
        c += tube(dc, 0.0020, px, B, halo * 0.7) * gain * 0.9;
        float beat = 0.5 + 0.5 * sin(time * 2.2);
        c += tube(dd, 0.0100 + 0.004 * power * beat, px, C, halo) * gain * 0.95;
    }

    // внутренние дуги
    {
        float a = ang + spin * 0.34;
        float s = fract(a / TAU * 3.0);
        // расстояние до ближайшего конца дуги с любой стороны разрыва
        float gap = max(min(s - 0.72, 1.0 - s), 0.0) * TAU / 3.0 * r;
        float d = length(vec2(gap, r - 0.535));
        c += tube(d, 0.0065, px, A, halo) * gain;
        a = ang - spin * 0.22;
        s = fract(a / TAU * 5.0);
        gap = max(min(s - 0.42, 1.0 - s), 0.0) * TAU / 5.0 * r;
        d = length(vec2(gap, r - 0.500));
        c += tube(d, 0.0022, px, C, halo * 0.6) * gain * 0.9;
    }
    c += tube(abs(r - 0.455), 0.0028 + 0.0012 * power, px, A, halo * 1.2) * gain;

    // ядро
    float alpha = 0.0;
    if (r < 0.47) {
        float m = 1.0 - smoothstep(0.445, 0.455, r);
        vec2 q = p * 3.2;
        float sw = r * 3.0 - time * (0.25 + 0.5 * power);
        q = rot(sw) * q;
        float n = fbm(q + vec2(time * 0.12, -time * 0.08));
        n = smoothstep(0.34, 0.92, n);
        float rim = smoothstep(0.10, 0.455, r);
        vec3 plasma = mix(B, A, n) * (n * (0.16 + 0.55 * power + 0.18 * hover)) * (0.25 + rim * 0.95);
        plasma += A * pow(rim, 5.0) * (0.20 + 0.40 * power + 0.2 * hover);
        c = mix(c, base.rgb * 0.85 + plasma, m);
        c += tube(abs(r - 0.455), 0.0028 + 0.0012 * power, px, A, halo * 1.2) * gain;
        alpha = m * 0.96;
    }

    // ударная волна при включении
    if (pulse > 0.0 && pulse < 1.0) {
        float rr = mix(0.46, 1.0 / scaleR * 0.99, 1.0 - pow(1.0 - pulse, 2.2));
        float d = abs(r - rr);
        float f = pow(1.0 - pulse, 1.4);
        c += colorOn.rgb * (exp(-d / 0.016) * 0.9 + exp(-d / 0.09) * 0.35) * f;
    }

    // нажатие слегка гасит круг, как будто его вдавили
    c *= 1.0 - press * 0.22;

    float edgeFade = 1.0 - smoothstep(0.90 / scaleR, 1.0 / scaleR, r);
    c *= mix(edgeFade, 1.0, step(r, 0.98));
    float a = max(alpha, clamp(max(c.r, max(c.g, c.b)) * 0.75, 0.0, 1.0));
    fragColor = vec4(c, a) * qt_Opacity;
}
