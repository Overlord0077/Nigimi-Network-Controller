#include "paint.h"

#include <algorithm>
#include <cmath>

/* Готовый код для видеокарты: tools/build_native.py собирает его из paint.hlsl */
#include "arrow.h"
#include "chroma.h"
#include "cover.h"
#include "glyph.h"
#include "luma.h"
#include "narrower.h"
#include "shorter.h"
#include "tame.h"

bool Sheet::shape(ID3D11Device *device, UINT wide, UINT tall, DXGI_FORMAT kind) {
    if (texture && wide == width && tall == height && kind == format) return false;
    D3D11_TEXTURE2D_DESC desc{};
    desc.Width = wide;
    desc.Height = tall;
    desc.MipLevels = desc.ArraySize = 1;
    desc.Format = kind;
    desc.SampleDesc.Count = 1;
    desc.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
    texture.Reset();
    target.Reset();
    view.Reset();
    need(device->CreateTexture2D(&desc, nullptr, &texture), "sheet");
    need(device->CreateRenderTargetView(texture.Get(), nullptr, &target), "sheet target");
    need(device->CreateShaderResourceView(texture.Get(), nullptr, &view), "sheet view");
    width = wide, height = tall, format = kind;
    return true;
}

void Back::put(ID3D11Texture2D *texture, int64_t when) {
    D3D11_TEXTURE2D_DESC desc;
    texture->GetDesc(&desc);
    if (desc.Width != shape_.Width || desc.Height != shape_.Height || desc.Format != shape_.Format) {
        free_.clear();
        busy_.clear();
        shape_ = desc;
    }
    Slot slot;
    if (free_.empty()) {
        desc.Usage = D3D11_USAGE_STAGING;
        desc.BindFlags = desc.MiscFlags = 0;
        desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
        need(gpu_->device->CreateTexture2D(&desc, nullptr, &slot.texture), "staging");
    } else {
        slot = free_.back();
        free_.pop_back();
    }
    slot.when = when;
    gpu_->context->CopyResource(slot.texture.Get(), texture);
    busy_.push_back(slot);
}

bool Back::take(const Take &use, bool all) {
    if (busy_.empty() || (!all && (int)busy_.size() <= late_)) return false;
    Slot slot = busy_.front();
    busy_.erase(busy_.begin());
    D3D11_MAPPED_SUBRESOURCE data;
    need(gpu_->context->Map(slot.texture.Get(), 0, D3D11_MAP_READ, 0, &data), "map");
    use(data, slot.when);
    gpu_->context->Unmap(slot.texture.Get(), 0);
    free_.push_back(slot);
    return true;
}

Painter::Painter(std::shared_ptr<Gpu> given) : gpu(std::move(given)) {
    ID3D11Device *device = gpu->device.Get();
    need(device->CreateVertexShader(cover_code, sizeof cover_code, nullptr, &cover_), "shader cover");
    need(device->CreateVertexShader(arrow_code, sizeof arrow_code, nullptr, &arrow_), "shader arrow");
    need(device->CreatePixelShader(narrower_code, sizeof narrower_code, nullptr, &narrower_), "shader narrower");
    need(device->CreatePixelShader(shorter_code, sizeof shorter_code, nullptr, &shorter_), "shader shorter");
    need(device->CreatePixelShader(tame_code, sizeof tame_code, nullptr, &tame_), "shader tame");
    need(device->CreatePixelShader(luma_code, sizeof luma_code, nullptr, &luma_), "shader luma");
    need(device->CreatePixelShader(chroma_code, sizeof chroma_code, nullptr, &chroma_), "shader chroma");
    need(device->CreatePixelShader(glyph_code, sizeof glyph_code, nullptr, &glyph_), "shader glyph");

    D3D11_BUFFER_DESC box{};
    box.ByteWidth = sizeof(Plan);
    box.Usage = D3D11_USAGE_DYNAMIC;
    box.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
    box.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
    need(device->CreateBuffer(&box, nullptr, &plan_), "plan");

    D3D11_SAMPLER_DESC smooth{};
    smooth.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR;
    smooth.AddressU = smooth.AddressV = smooth.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
    smooth.MaxLOD = D3D11_FLOAT32_MAX;
    need(device->CreateSamplerState(&smooth, &blend_), "sampler");

    D3D11_BLEND_DESC over{};
    over.RenderTarget[0].BlendEnable = TRUE;
    over.RenderTarget[0].SrcBlend = D3D11_BLEND_SRC_ALPHA;
    over.RenderTarget[0].DestBlend = D3D11_BLEND_INV_SRC_ALPHA;
    over.RenderTarget[0].BlendOp = over.RenderTarget[0].BlendOpAlpha = D3D11_BLEND_OP_ADD;
    over.RenderTarget[0].SrcBlendAlpha = D3D11_BLEND_ZERO;
    over.RenderTarget[0].DestBlendAlpha = D3D11_BLEND_ONE;
    over.RenderTarget[0].RenderTargetWriteMask = D3D11_COLOR_WRITE_ENABLE_ALL;
    need(device->CreateBlendState(&over, &over_), "blend");
}

void Painter::draw(ID3D11PixelShader *shader, ID3D11ShaderResourceView *from, ID3D11RenderTargetView *to,
                   const D3D11_VIEWPORT &where, const Plan &plan, bool sprite) {
    ID3D11DeviceContext *context = gpu->context.Get();
    D3D11_MAPPED_SUBRESOURCE place;
    need(context->Map(plan_.Get(), 0, D3D11_MAP_WRITE_DISCARD, 0, &place), "plan map");
    memcpy(place.pData, &plan, sizeof plan);
    context->Unmap(plan_.Get(), 0);
    ID3D11ShaderResourceView *none = nullptr;
    context->PSSetShaderResources(0, 1, &none); /* нельзя читать лист, на котором рисуют */
    context->OMSetRenderTargets(1, &to, nullptr);
    context->OMSetBlendState(sprite ? over_.Get() : nullptr, nullptr, 0xFFFFFFFF);
    context->RSSetViewports(1, &where);
    context->IASetInputLayout(nullptr);
    context->IASetPrimitiveTopology(sprite ? D3D11_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP : D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    context->VSSetShader(sprite ? arrow_.Get() : cover_.Get(), nullptr, 0);
    context->PSSetShader(shader, nullptr, 0);
    context->VSSetConstantBuffers(0, 1, plan_.GetAddressOf());
    context->PSSetConstantBuffers(0, 1, plan_.GetAddressOf());
    context->PSSetSamplers(0, 1, blend_.GetAddressOf());
    context->PSSetShaderResources(0, 1, &from);
    context->Draw(sprite ? 4 : 3, 0);
    context->PSSetShaderResources(0, 1, &none);
    ID3D11RenderTargetView *nowhere = nullptr;
    context->OMSetRenderTargets(1, &nowhere, nullptr);
}

const Sheet &Painter::fit(const Sheet &picture, UINT width, UINT height, Canvas &canvas) {
    const UINT wide = canvas.width, tall = canvas.height;
    /* лишние одна-две точки с краю просто не берём: из-за них растягивать всю картинку глупо */
    if (width >= wide && width - wide < 4 && height >= tall && height - tall < 4) return picture;
    const double scale = std::min((double)wide / width, (double)tall / height);
    UINT w = (UINT)std::lround(width * scale), h = (UINT)std::lround(height * scale);
    if (wide - w < 4) w = wide;
    if (tall - h < 4) h = tall;
    const float left = (float)((wide - w) / 4 * 2), top = (float)((tall - h) / 4 * 2);
    ID3D11Device *device = gpu->device.Get();
    canvas.between.shape(device, w, height, DXGI_FORMAT_R16G16B16A16_FLOAT);
    canvas.ready.shape(device, wide, tall, DXGI_FORMAT_B8G8R8A8_UNORM);
    if (w < wide || h < tall) {
        const float black[4] = {0, 0, 0, 1};
        gpu->context->ClearRenderTargetView(canvas.ready.target.Get(), black);
    }
    Plan plan{};
    plan.step[0] = (float)width / w;
    plan.size[0] = (float)width, plan.size[1] = (float)height;
    draw(narrower_.Get(), picture.view.Get(), canvas.between.target.Get(), {0, 0, (float)w, (float)height, 0, 1}, plan);
    plan.origin[0] = left, plan.origin[1] = top;
    plan.step[1] = (float)height / h;
    plan.size[0] = (float)w;
    draw(shorter_.Get(), canvas.between.view.Get(), canvas.ready.target.Get(), {left, top, (float)w, (float)h, 0, 1}, plan);
    return canvas.ready;
}

void Painter::film(const Sheet &picture, UINT width, UINT height, ID3D11RenderTargetView *luma, ID3D11RenderTargetView *chroma) {
    Plan plan{};
    plan.size[0] = (float)picture.width, plan.size[1] = (float)picture.height;
    draw(luma_.Get(), picture.view.Get(), luma, {0, 0, (float)width, (float)height, 0, 1}, plan);
    draw(chroma_.Get(), picture.view.Get(), chroma, {0, 0, (float)(width / 2), (float)(height / 2), 0, 1}, plan);
}

void Painter::tame(const Sheet &light, float white, Sheet &out) {
    Plan plan{};
    plan.white = white;
    out.shape(gpu->device.Get(), light.width, light.height, DXGI_FORMAT_B8G8R8A8_UNORM);
    draw(tame_.Get(), light.view.Get(), out.target.Get(), {0, 0, (float)light.width, (float)light.height, 0, 1}, plan);
}

void Painter::put(const Sheet &sprite, int x, int y, Sheet &out) {
    Plan plan{};
    plan.origin[0] = 2.0f * x / out.width - 1, plan.origin[1] = 1 - 2.0f * y / out.height;
    plan.step[0] = 2.0f * sprite.width / out.width, plan.step[1] = 2.0f * sprite.height / out.height;
    draw(glyph_.Get(), sprite.view.Get(), out.target.Get(), {0, 0, (float)out.width, (float)out.height, 0, 1}, plan, true);
}
