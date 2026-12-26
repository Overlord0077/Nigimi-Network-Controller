/* Рисование на видеокарте: уменьшить кадр, перевести его в цвета видео, вернуть картинку в память. */
#ifndef NIGIMI_PAINT_H
#define NIGIMI_PAINT_H

#include "cam.h"

/* Лист, на котором рисуют и с которого читают. */
struct Sheet {
    ComPtr<ID3D11Texture2D> texture;
    ComPtr<ID3D11RenderTargetView> target;
    ComPtr<ID3D11ShaderResourceView> view;
    UINT width = 0, height = 0;
    DXGI_FORMAT format = DXGI_FORMAT_UNKNOWN;

    /* Меняет размер, если он стал другим. true: лист новый, на нём ничего нет. */
    bool shape(ID3D11Device *device, UINT wide, UINT tall, DXGI_FORMAT kind);
};

/* Холст готового размера и всё, что нужно, чтобы вписать в него картинку. */
struct Canvas {
    UINT width = 0, height = 0;
    Sheet between, ready;
};

/* Возвращает нарисованное из видеокарты в память. Готовое забирают через пару кадров, и видеокарта никого не ждёт. */
class Back {
public:
    using Take = std::function<void(const D3D11_MAPPED_SUBRESOURCE &, int64_t when)>;

    explicit Back(std::shared_ptr<Gpu> gpu, int late) : gpu_(std::move(gpu)), late_(late) {}
    void put(ID3D11Texture2D *texture, int64_t when);
    /* Отдаёт самый старый кадр, который успел пролежать late кадров. all: даже если не успел. */
    bool take(const Take &use, bool all = false);

private:
    struct Slot {
        ComPtr<ID3D11Texture2D> texture;
        int64_t when = 0;
    };
    std::shared_ptr<Gpu> gpu_;
    std::vector<Slot> free_, busy_;
    D3D11_TEXTURE2D_DESC shape_{};
    int late_;
};

class Painter {
public:
    explicit Painter(std::shared_ptr<Gpu> gpu);

    /* Вписывает width x height точек листа в холст. Уже подходит: возвращает тот же лист. */
    const Sheet &fit(const Sheet &picture, UINT width, UINT height, Canvas &canvas);
    /* Яркость и цвет для сжатия. */
    void film(const Sheet &picture, UINT width, UINT height, ID3D11RenderTargetView *luma, ID3D11RenderTargetView *chroma);
    /* Кадр с экрана HDR в обычных цветах. */
    void tame(const Sheet &light, float white, Sheet &out);
    /* Картинка поверх листа: стрелка мыши. */
    void put(const Sheet &sprite, int x, int y, Sheet &out);

    std::shared_ptr<Gpu> gpu;

private:
    struct Plan {
        float origin[2], from[2], step[2], size[2], white, spare[3];
    };
    void draw(ID3D11PixelShader *shader, ID3D11ShaderResourceView *from, ID3D11RenderTargetView *to, const D3D11_VIEWPORT &where,
              const Plan &plan, bool sprite = false);

    ComPtr<ID3D11VertexShader> cover_, arrow_;
    ComPtr<ID3D11PixelShader> narrower_, shorter_, tame_, luma_, chroma_, glyph_;
    ComPtr<ID3D11Buffer> plan_;
    ComPtr<ID3D11SamplerState> blend_;
    ComPtr<ID3D11BlendState> over_;
};

#endif
