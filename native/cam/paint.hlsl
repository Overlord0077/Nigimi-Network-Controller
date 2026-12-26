// Готовит кадр к сжатию: уменьшает его без ряби и лесенки и переводит в цвета видео.

cbuffer Plan : register(b0) {
    float2 origin; // где на холсте начинается картинка
    float2 from;   // точка источника, с которой начинаем
    float2 step;   // сколько точек источника приходится на одну точку холста
    float2 size;   // размер источника
    float white;   // яркость белого у HDR, 1 у обычного экрана
    float3 spare;
};

Texture2D<float4> picture : register(t0);
SamplerState blend : register(s0);

// Один треугольник, который закрывает весь холст
float4 cover(uint id : SV_VertexID) : SV_Position {
    return float4(id == 1 ? 3 : -1, id == 2 ? -3 : 1, 0, 1);
}

// Бикубический фильтр: буквы на уменьшенной картинке остаются читаемыми
float weight(float x) {
    x = abs(x);
    if (x < 1) return (1.5 * x - 2.5) * x * x + 1;
    return x < 2 ? ((2.5 - 0.5 * x) * x - 4) * x + 2 : 0;
}

float3 pull(float middle, float stretch, float across, float limit, bool down) {
    float wide = max(stretch, 1);
    float first = ceil(middle - 2 * wide - 0.5), last = floor(middle + 2 * wide - 0.5);
    float3 sum = 0;
    float total = 0;
    [loop] for (float at = first; at <= last; at++) {
        float part = weight((at + 0.5 - middle) / wide);
        float place = clamp(at, 0, limit - 1);
        sum += picture.Load(down ? int3(across, place, 0) : int3(place, across, 0)).rgb * part;
        total += part;
    }
    return sum / total;
}

float4 narrower(float4 at : SV_Position) : SV_Target {
    return float4(pull(from.x + (at.x - origin.x) * step.x, step.x, at.y - 0.5, size.x, false), 1);
}

float4 shorter(float4 at : SV_Position) : SV_Target {
    return float4(saturate(pull(from.y + (at.y - origin.y) * step.y, step.y, at.x - origin.x - 0.5, size.y, true)), 1);
}

// Экран с HDR отдаёт свет, а не готовые цвета. Белый приводим к обычному белому, самое яркое мягко прижимаем
float4 tame(float4 at : SV_Position) : SV_Target {
    float3 light = max(picture.Load(int3(at.xy, 0)).rgb, 0) * white;
    float top = max(light.r, max(light.g, light.b));
    if (top > 0.8) light *= (1 - 0.2 * exp((0.8 - top) * 5)) / top;
    return float4(light <= 0.0031308 ? light * 12.92 : 1.055 * pow(abs(light), 1 / 2.4) - 0.055, 1);
}

static const float3 BRIGHT = float3(0.2126, 0.7152, 0.0722); // BT.709

float luma(float4 at : SV_Position) : SV_Target {
    return (dot(picture.Load(int3(at.xy, 0)).rgb, BRIGHT) * 219 + 16) / 255;
}

// Цвет хранится один на четыре точки, а по ширине он привязан к левой из них
float2 chroma(float4 at : SV_Position) : SV_Target {
    float2 corner = (at.xy - 0.5) * 2 + float2(0, 1);
    float3 c = (picture.SampleLevel(blend, corner / size, 0).rgb + picture.SampleLevel(blend, (corner + float2(1, 0)) / size, 0).rgb) / 2;
    float y = dot(c, BRIGHT);
    return (float2((c.b - y) / 1.8556, (c.r - y) / 1.5748) * 224 + 128) / 255;
}

// Стрелка мыши: съёмка всего экрана её не видит, поэтому рисуем сами. origin и size: где она на холсте
struct Corner {
    float4 at : SV_Position;
    float2 on : TEXCOORD;
};

Corner arrow(uint id : SV_VertexID) {
    Corner c;
    c.on = float2(id & 1, id >> 1);
    c.at = float4(origin.x + c.on.x * step.x, origin.y - c.on.y * step.y, 0, 1);
    return c;
}

float4 glyph(Corner c) : SV_Target {
    return picture.SampleLevel(blend, c.on, 0);
}
