#include "aac.h"

#include <mfapi.h>
#include <mferror.h>
#include <mfidl.h>
#include <mftransform.h>
#include <wmcodecdsp.h>

#include <cmath>

namespace {

/* Кодировщик, который есть в каждой Windows. */
class WindowsAac final : public Aac {
public:
    explicit WindowsAac(UINT rate) {
        need(CoCreateInstance(CLSID_AACMFTEncoder, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&mft_)), "aac");
        need(mft_->SetInputType(0, kind(MFAudioFormat_PCM, RATE * 4).Get(), 0), "aac input");
        ComPtr<IMFMediaType> out = kind(MFAudioFormat_AAC, rate / 8);
        out->SetUINT32(MF_MT_AAC_PAYLOAD_TYPE, 0);
        need(mft_->SetOutputType(0, out.Get(), 0), "aac output");
        need(mft_->ProcessMessage(MFT_MESSAGE_NOTIFY_BEGIN_STREAMING, 0), "aac start");
    }

    void put(const float *sound, const Press::Take &take) override {
        ComPtr<IMFSample> sample;
        ComPtr<IMFMediaBuffer> buffer;
        BYTE *place = nullptr;
        need(MFCreateSample(&sample), "aac");
        need(MFCreateMemoryBuffer(BLOCK * 4, &buffer), "aac");
        need(sample->AddBuffer(buffer.Get()), "aac");
        need(buffer->Lock(&place, nullptr, nullptr), "aac");
        for (int i = 0; i < BLOCK * 2; i++) ((int16_t *)place)[i] = (int16_t)std::lrintf(soft(sound[i]) * 32767);
        buffer->Unlock();
        buffer->SetCurrentLength(BLOCK * 4);
        sample->SetSampleTime(given_ * BLOCK * SECOND / RATE);
        sample->SetSampleDuration(BLOCK * SECOND / RATE);
        given_++;
        need(mft_->ProcessInput(0, sample.Get(), 0), "aac");
        while (drink(take)) {}
    }

private:
    static float soft(float value) { /* громче предела не хрипит, а мягко прижимается */
        const float size = std::fabs(value);
        return size <= 0.9f ? value : std::copysign(0.9f + 0.1f * std::tanh((size - 0.9f) * 10), value);
    }

    static ComPtr<IMFMediaType> kind(const GUID &what, UINT bytes) {
        ComPtr<IMFMediaType> type;
        need(MFCreateMediaType(&type), "aac type");
        type->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Audio);
        type->SetGUID(MF_MT_SUBTYPE, what);
        type->SetUINT32(MF_MT_AUDIO_BITS_PER_SAMPLE, 16);
        type->SetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, RATE);
        type->SetUINT32(MF_MT_AUDIO_NUM_CHANNELS, 2);
        type->SetUINT32(MF_MT_AUDIO_AVG_BYTES_PER_SECOND, bytes);
        if (what == MFAudioFormat_PCM) type->SetUINT32(MF_MT_AUDIO_BLOCK_ALIGNMENT, 4);
        return type;
    }

    bool drink(const Press::Take &take) {
        MFT_OUTPUT_DATA_BUFFER box{};
        ComPtr<IMFSample> sample;
        ComPtr<IMFMediaBuffer> buffer;
        DWORD status = 0, size = 0;
        BYTE *data = nullptr;
        need(MFCreateSample(&sample), "aac");
        need(MFCreateMemoryBuffer(8192, &buffer), "aac");
        need(sample->AddBuffer(buffer.Get()), "aac");
        box.pSample = sample.Get();
        const HRESULT hr = mft_->ProcessOutput(0, 1, &box, &status);
        if (box.pEvents) box.pEvents->Release();
        if (hr == MF_E_TRANSFORM_NEED_MORE_INPUT) return false;
        need(hr, "aac");
        need(buffer->Lock(&data, nullptr, &size), "aac");
        Piece piece;
        piece.sound = piece.key = true;
        piece.when = made_++;
        piece.data.assign(data, data + size);
        buffer->Unlock();
        take(std::move(piece));
        return true;
    }

    ComPtr<IMFTransform> mft_;
    int64_t given_ = 0, made_ = 0;
};

}  // namespace

std::unique_ptr<Aac> open_aac(UINT rate) { return std::make_unique<WindowsAac>(rate); }
