#include "press.h"

#include <codecapi.h>
#include <mfapi.h>
#include <mferror.h>
#include <mfidl.h>
#include <mftransform.h>
#include <strmif.h>
#include <wmcodecdsp.h>

#include <algorithm>
#include <cmath>
#include <condition_variable>
#include <deque>
#include <map>
#include <utility>

#include "avc.h"

namespace {

constexpr int KEYS = 2; /* ключевой кадр раз в столько секунд: с него начинается любой отрезок */

/* Разбирает то, что отдал кодировщик, на куски для файла. */
class Unpack {
public:
    Unpack(UINT fps, Press::Take take) : fps_(fps), take_(std::move(take)) {}

    void header(IMFTransform *from) {
        ComPtr<IMFMediaType> type;
        UINT8 *data = nullptr;
        UINT32 size = 0;
        if (SUCCEEDED(from->GetOutputCurrentType(0, &type)) &&
            SUCCEEDED(type->GetAllocatedBlob(MF_MT_MPEG_SEQUENCE_HEADER, &data, &size))) {
            const uint8_t *at = data;
            for (Nal nal; avc_next(&at, data + size, &nal);) note(nal);
            CoTaskMemFree(data);
        }
    }

    void sample(IMFSample *sample) {
        ComPtr<IMFMediaBuffer> buffer;
        LONGLONG shown = 0;
        UINT64 order = 0;
        BYTE *data = nullptr;
        DWORD size = 0;
        need(sample->GetSampleTime(&shown), "frame time");
        need(sample->ConvertToContiguousBuffer(&buffer), "frame");
        need(buffer->Lock(&data, nullptr, &size), "frame lock");
        Piece piece;
        quality = -1;
        piece.data.reserve(size + 16);
        const uint8_t *at = data;
        for (Nal nal; avc_next(&at, data + size, &nal);) {
            const int kind = nal.size ? nal.data[0] & 31 : FILLER;
            if (kind == AVC_MARK || kind == FILLER || note(nal)) continue;
            piece.key |= kind == AVC_KEY;
            quality = std::max(quality, avc_quality(&form_, &nal));
            const uint8_t length[4] = {(uint8_t)(nal.size >> 24), (uint8_t)(nal.size >> 16), (uint8_t)(nal.size >> 8), (uint8_t)nal.size};
            piece.data.insert(piece.data.end(), length, length + 4);
            piece.data.insert(piece.data.end(), nal.data, nal.data + nal.size);
        }
        buffer->Unlock();
        if (piece.data.empty()) return;
        const int64_t number = place(shown);
        const bool swapped = SUCCEEDED(sample->GetUINT64(MFSampleExtension_DecodeTimestamp, &order));
        piece.when = swapped ? std::min(place((int64_t)order), number) : number;
        piece.shift = (int32_t)(number - piece.when);
        key = piece.key;
        if (key) piece.head = head();
        take_(std::move(piece));
    }

    int quality = -1; /* насколько грубо сжат последний кадр, -1: непонятно */
    bool key = false; /* он был ключевым */

private:
    static constexpr int FILLER = 12;

    /* Время кадра ровно по сетке: у самого времени есть округление. */
    int64_t place(int64_t time) const { return (time * fps_ + SECOND / 2) / SECOND * 90000 / fps_; }

    bool note(const Nal &nal) {
        const int kind = nal.data[0] & 31;
        if (kind != AVC_SPS && kind != AVC_PPS) return false;
        avc_learn(&form_, &nal);
        std::vector<uint8_t> fresh(nal.size + 64);
        if (kind == AVC_SPS) {
            fresh.resize(avc_paint(nal.data, nal.size, fresh.data(), (uint32_t)fresh.size()));
            if (fresh.empty()) fresh.assign(nal.data, nal.data + nal.size); /* непонятный заголовок не трогаем */
        } else {
            fresh.assign(nal.data, nal.data + nal.size);
        }
        std::vector<uint8_t> &mine = kind == AVC_SPS ? sps_ : pps_;
        if (mine != fresh) mine = std::move(fresh), head_.reset();
        return true;
    }

    std::shared_ptr<const std::vector<uint8_t>> head() {
        if (!head_ && !sps_.empty() && !pps_.empty()) {
            const Nal sps{sps_.data(), (uint32_t)sps_.size()}, pps{pps_.data(), (uint32_t)pps_.size()};
            std::vector<uint8_t> out(sps_.size() + pps_.size() + 64);
            out.resize(avc_head(&sps, &pps, out.data(), (uint32_t)out.size()));
            if (!out.empty()) head_ = std::make_shared<const std::vector<uint8_t>>(std::move(out));
        }
        return head_;
    }

    const UINT fps_;
    const Press::Take take_;
    AvcForm form_{};
    std::vector<uint8_t> sps_, pps_;
    std::shared_ptr<const std::vector<uint8_t>> head_;
};

/* Не даёт видео весить зря. Кодировщик старается истратить все биты, даже когда на экране ничего не происходит:
 * картинка уже чёткая, поэтому просим его тратить меньше. Пошло движение: сразу разрешаем больше. */
class Thrift {
public:
    explicit Thrift(const Shape &shape)
        : aim_(shape.calm), most_(shape.rate), least_(std::max(shape.rate / 10, 200000u)), pause_((int)shape.fps / 4), rate_(shape.rate) {}

    /* Сжат ещё один кадр. Возвращает новый битрейт или 0: пусть остаётся прежним. */
    UINT see(const Unpack &frame) {
        if (!aim_ || frame.quality < 0 || frame.key) return 0;
        sum_ += frame.quality;
        count_++;
        const double extra = sum_ / count_ - aim_; /* больше нуля: сжато грубее, чем хочется */
        if (count_ < (extra > 4 ? 3 : pause_)) return 0;
        sum_ = count_ = 0;
        const double times = std::pow(2, extra > 0 ? extra / 6 : std::max(extra / 12, -0.5)); /* 6 единиц грубости: вдвое меньше бит */
        const UINT fresh = (UINT)std::clamp(rate_ * times, (double)least_, (double)most_);
        if (std::abs((double)fresh - rate_) < rate_ * 0.05) return 0;
        rate_ = fresh;
        return fresh;
    }

private:
    const int aim_;
    const UINT most_, least_;
    const int pause_;
    UINT rate_;
    double sum_ = 0;
    int count_ = 0;
};

/* Настройки, общие для любого кодировщика. Чего он не понимает, то и не нужно. */
class Knobs {
public:
    explicit Knobs(IMFTransform *mft) { mft->QueryInterface(IID_PPV_ARGS(&api_)); }

    bool set(const GUID &what, UINT32 value) { return put(what, value, false); }
    void spend(UINT rate) {
        if (rate) set(CODECAPI_AVEncCommonMeanBitRate, rate);
    }
    bool flag(const GUID &what, bool on) { return put(what, on, true); }

    void usual(const Shape &shape, bool card) {
        if (!set(CODECAPI_AVEncCommonRateControlMode, eAVEncCommonRateControlMode_PeakConstrainedVBR))
            set(CODECAPI_AVEncCommonRateControlMode, eAVEncCommonRateControlMode_CBR);
        set(CODECAPI_AVEncCommonMeanBitRate, shape.rate);
        set(CODECAPI_AVEncCommonMaxBitRate, shape.rate * 2);
        set(CODECAPI_AVEncCommonBufferSize, shape.rate / 4); /* в байтах: секунда самого щедрого битрейта, больше впрок не копить */
        if (shape.calm) set(CODECAPI_AVEncVideoMinQP, (UINT32)shape.calm); /* кто это умеет, сам не сожмёт чётче. За остальными следит Thrift */
        set(CODECAPI_AVEncMPVGOPSize, shape.fps * KEYS);
        set(CODECAPI_AVEncMPVDefaultBPictureCount, 0);
        set(CODECAPI_AVEncVideoTemporalLayerCount, 1);
        flag(CODECAPI_AVEncH264CABACEnable, true);
        if (!card) flag(CODECAPI_AVLowLatencyMode, true); /* видеокарта от спешки сжимает хуже */
        /* 0 быстрее, 100 красивее. Процессору красоту делать некогда, видеокарте тяжело только с 4K */
        const bool heavy = (uint64_t)shape.width * shape.height * shape.fps > 2560ull * 1440 * 60;
        set(CODECAPI_AVEncCommonQualityVsSpeed, !card ? 10 : heavy ? 34 : 70);
    }

private:
    bool put(const GUID &what, UINT32 value, bool flag) {
        VARIANT box;
        VariantInit(&box);
        if (flag) box.vt = VT_BOOL, box.boolVal = value ? VARIANT_TRUE : VARIANT_FALSE;
        else box.vt = VT_UI4, box.ulVal = value;
        return api_ && SUCCEEDED(api_->SetValue(&what, &box));
    }

    ComPtr<ICodecAPI> api_;
};

ComPtr<IMFMediaType> kind(const Shape &shape, const GUID &what) {
    ComPtr<IMFMediaType> type;
    need(MFCreateMediaType(&type), "type");
    type->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video);
    type->SetGUID(MF_MT_SUBTYPE, what);
    type->SetUINT32(MF_MT_INTERLACE_MODE, MFVideoInterlace_Progressive);
    MFSetAttributeSize(type.Get(), MF_MT_FRAME_SIZE, shape.width, shape.height);
    MFSetAttributeRatio(type.Get(), MF_MT_FRAME_RATE, shape.fps, 1);
    MFSetAttributeRatio(type.Get(), MF_MT_PIXEL_ASPECT_RATIO, 1, 1);
    if (what == MFVideoFormat_H264) {
        type->SetUINT32(MF_MT_AVG_BITRATE, shape.rate);
        type->SetUINT32(MF_MT_MPEG2_PROFILE, eAVEncH264VProfile_High);
    }
    return type;
}

void agree(IMFTransform *mft, const Shape &shape) {
    need(mft->SetOutputType(0, kind(shape, MFVideoFormat_H264).Get(), 0), "encoder output");
    need(mft->SetInputType(0, kind(shape, MFVideoFormat_NV12).Get(), 0), "encoder input");
}

void start(IMFTransform *mft) {
    mft->ProcessMessage(MFT_MESSAGE_COMMAND_FLUSH, 0); /* просят все образцы, но кодировщик Microsoft до начала работы отказывается */
    need(mft->ProcessMessage(MFT_MESSAGE_NOTIFY_BEGIN_STREAMING, 0), "encoder begin");
    need(mft->ProcessMessage(MFT_MESSAGE_NOTIFY_START_OF_STREAM, 0), "encoder start");
}

/* Забирает один готовый кусок. S_FALSE: кодировщик сменил формат, звать ещё раз. */
HRESULT pull(IMFTransform *mft, Unpack &unpack) {
    MFT_OUTPUT_STREAM_INFO info{};
    MFT_OUTPUT_DATA_BUFFER box{};
    ComPtr<IMFSample> own;
    DWORD status = 0;
    need(mft->GetOutputStreamInfo(0, &info), "encoder info");
    if (!(info.dwFlags & (MFT_OUTPUT_STREAM_PROVIDES_SAMPLES | MFT_OUTPUT_STREAM_CAN_PROVIDE_SAMPLES))) {
        ComPtr<IMFMediaBuffer> buffer;
        need(MFCreateSample(&own), "out sample");
        need(MFCreateMemoryBuffer(std::max<DWORD>(info.cbSize, 1 << 20), &buffer), "out buffer");
        need(own->AddBuffer(buffer.Get()), "out buffer");
        box.pSample = own.Get();
    }
    const HRESULT hr = mft->ProcessOutput(0, 1, &box, &status);
    if (box.pEvents) box.pEvents->Release();
    ComPtr<IMFSample> given;
    if (own) given = own;
    else given.Attach(box.pSample);
    if (hr == MF_E_TRANSFORM_STREAM_CHANGE) {
        ComPtr<IMFMediaType> type;
        need(mft->GetOutputAvailableType(0, 0, &type), "encoder change");
        need(mft->SetOutputType(0, type.Get(), 0), "encoder change");
        unpack.header(mft);
        return S_FALSE;
    }
    if (SUCCEEDED(hr) && given) unpack.sample(given.Get());
    return hr;
}

/* --- видеокарта ---------------------------------------------------------------------------------------- */

ComPtr<IMFActivate> find_card(const LUID &luid) {
    const MFT_REGISTER_TYPE_INFO in{MFMediaType_Video, MFVideoFormat_NV12}, out{MFMediaType_Video, MFVideoFormat_H264};
    ComPtr<IMFAttributes> where;
    ComPtr<IMFActivate> first;
    IMFActivate **list = nullptr;
    UINT32 count = 0;
    if (FAILED(MFCreateAttributes(&where, 1)) || FAILED(where->SetBlob(MFT_ENUM_ADAPTER_LUID, (const UINT8 *)&luid, sizeof luid)) ||
        FAILED(MFTEnum2(MFT_CATEGORY_VIDEO_ENCODER, MFT_ENUM_FLAG_HARDWARE | MFT_ENUM_FLAG_SORTANDFILTER, &in, &out, where.Get(), &list,
                        &count)))
        return nullptr;
    for (UINT32 i = 0; i < count; i++) {
        if (!first) first = list[i];
        list[i]->Release();
    }
    CoTaskMemFree(list);
    return first;
}

std::string title(IMFActivate *activate) {
    wchar_t *text = nullptr;
    UINT32 length = 0;
    if (FAILED(activate->GetAllocatedString(MFT_FRIENDLY_NAME_Attribute, &text, &length))) return "H.264";
    std::string out = narrow(text);
    CoTaskMemFree(text);
    return out;
}

/* Кодировщик видеокарты работает сам по себе и событиями говорит, когда ему нужен кадр и когда готов кусок. */
class CardPress final : public Press {
    class News final : public IMFAsyncCallback {
    public:
        explicit News(CardPress *owner) : owner_(owner) {}
        void forget() { /* после этого вызовов точно не будет */
            std::lock_guard<std::mutex> hold(lock_);
            owner_ = nullptr;
        }
        HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id, void **out) override {
            if (id != __uuidof(IUnknown) && id != __uuidof(IMFAsyncCallback)) {
                *out = nullptr;
                return E_NOINTERFACE;
            }
            AddRef();
            *out = static_cast<IMFAsyncCallback *>(this);
            return S_OK;
        }
        ULONG STDMETHODCALLTYPE AddRef() override { return ++count_; }
        ULONG STDMETHODCALLTYPE Release() override {
            const ULONG left = --count_;
            if (!left) delete this;
            return left;
        }
        HRESULT STDMETHODCALLTYPE GetParameters(DWORD *, DWORD *) override { return E_NOTIMPL; }
        HRESULT STDMETHODCALLTYPE Invoke(IMFAsyncResult *result) override {
            std::lock_guard<std::mutex> hold(lock_);
            if (owner_) owner_->news(result);
            return S_OK;
        }

    private:
        std::atomic<ULONG> count_{1};
        std::mutex lock_;
        CardPress *owner_;
    };

public:
    CardPress(Painter &painter, const Shape &shape, Take take, ComPtr<IMFActivate> found)
        : painter_(painter), shape_(shape), found_(std::move(found)), unpack_(shape.fps, std::move(take)), thrift_(shape) {
        card = true;
        name = title(found_.Get());
        try {
            open();
        } catch (...) {
            close();
            throw;
        }
    }

    ~CardPress() override { close(); }

    bool put(const Sheet &picture, int64_t number, bool key) override {
        if (FAILED(broken_)) throw Fail{"encoder", broken_};
        want_key_ |= key || number >= next_key_;
        ComPtr<IMFSample> sample;
        const HRESULT hr = pool_->AllocateSample(&sample);
        if (hr == MF_E_SAMPLEALLOCATOR_EMPTY) return false;
        need(hr, "frame");
        const Planes &planes = planes_of(sample.Get());
        painter_.film(picture, shape_.width, shape_.height, planes.luma.Get(), planes.chroma.Get());
        painter_.gpu->context->Flush();
        sample->SetSampleTime(number * SECOND / shape_.fps);
        sample->SetSampleDuration(SECOND / shape_.fps);
        if (want_key_) next_key_ = number + shape_.fps * KEYS;
        std::lock_guard<std::mutex> hold(lock_);
        queue_.push_back({std::move(sample), std::exchange(want_key_, false)});
        feed();
        return true;
    }

    void finish() override {
        for (int i = 0; i < 200 && SUCCEEDED(broken_); i++) {
            {
                std::lock_guard<std::mutex> hold(lock_);
                feed();
                if (queue_.empty()) break;
            }
            Sleep(5);
        }
        if (FAILED(broken_) || FAILED(mft_->ProcessMessage(MFT_MESSAGE_NOTIFY_END_OF_STREAM, 0)) ||
            FAILED(mft_->ProcessMessage(MFT_MESSAGE_COMMAND_DRAIN, 0)))
            return;
        drained_.wait(3000);
    }

private:
    struct Planes {
        ComPtr<ID3D11RenderTargetView> luma, chroma;
    };
    struct Next {
        ComPtr<IMFSample> sample;
        bool key;
    };

    void open() {
        need(found_->ActivateObject(IID_PPV_ARGS(&mft_)), "encoder");
        ComPtr<IMFAttributes> traits;
        need(mft_->GetAttributes(&traits), "encoder traits");
        need(traits->SetUINT32(MF_TRANSFORM_ASYNC_UNLOCK, TRUE), "encoder unlock");
        UINT token = 0;
        need(MFCreateDXGIDeviceManager(&token, &manager_), "device manager");
        need(manager_->ResetDevice(painter_.gpu->device.Get(), token), "device manager");
        need(mft_->ProcessMessage(MFT_MESSAGE_SET_D3D_MANAGER, (ULONG_PTR)manager_.Get()), "encoder device");
        knobs_ = std::make_unique<Knobs>(mft_.Get());
        knobs_->usual(shape_, true);
        agree(mft_.Get(), shape_);
        unpack_.header(mft_.Get());

        ComPtr<IMFAttributes> wish;
        need(MFCreateAttributes(&wish, 2), "pool");
        wish->SetUINT32(MF_SA_D3D11_BINDFLAGS, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE);
        wish->SetUINT32(MF_SA_BUFFERS_PER_SAMPLE, 1);
        need(MFCreateVideoSampleAllocatorEx(IID_PPV_ARGS(&pool_)), "pool");
        need(pool_->SetDirectXManager(manager_.Get()), "pool device");
        need(pool_->InitializeSampleAllocatorEx(4, 12, wish.Get(), kind(shape_, MFVideoFormat_NV12).Get()), "pool start");

        need(mft_.As(&events_), "encoder events");
        news_.Attach(new News(this));
        need(events_->BeginGetEvent(news_.Get(), nullptr), "encoder events");
        start(mft_.Get());
    }

    void close() {
        if (news_) news_->forget();
        ComPtr<IMFShutdown> door;
        if (mft_ && SUCCEEDED(mft_.As(&door))) door->Shutdown();
        events_.Reset();
        queue_.clear();
        mft_.Reset();
        found_->ShutdownObject();
    }

    /* Кадры ходят по кругу, поэтому холсты для них заводятся один раз. */
    const Planes &planes_of(IMFSample *sample) {
        ComPtr<IMFMediaBuffer> buffer;
        ComPtr<IMFDXGIBuffer> inside;
        ComPtr<ID3D11Texture2D> texture;
        UINT slice = 0;
        DWORD most = 0;
        need(sample->GetBufferByIndex(0, &buffer), "frame buffer");
        if (SUCCEEDED(buffer->GetMaxLength(&most))) buffer->SetCurrentLength(most);
        need(buffer.As(&inside), "frame texture");
        need(inside->GetResource(IID_PPV_ARGS(&texture)), "frame texture");
        need(inside->GetSubresourceIndex(&slice), "frame texture");
        Planes &planes = planes_[{texture.Get(), slice}];
        if (!planes.luma) {
            D3D11_TEXTURE2D_DESC desc;
            texture->GetDesc(&desc);
            auto view = [&](DXGI_FORMAT format, ComPtr<ID3D11RenderTargetView> &out) {
                D3D11_RENDER_TARGET_VIEW_DESC how{};
                how.Format = format;
                how.ViewDimension = desc.ArraySize > 1 ? D3D11_RTV_DIMENSION_TEXTURE2DARRAY : D3D11_RTV_DIMENSION_TEXTURE2D;
                if (desc.ArraySize > 1) how.Texture2DArray.FirstArraySlice = slice, how.Texture2DArray.ArraySize = 1;
                need(painter_.gpu->device->CreateRenderTargetView(texture.Get(), &how, &out), "frame plane");
            };
            view(DXGI_FORMAT_R8_UNORM, planes.luma);
            view(DXGI_FORMAT_R8G8_UNORM, planes.chroma);
        }
        return planes;
    }

    void feed() {
        while (wants_ > 0 && !queue_.empty()) {
            Next &next = queue_.front();
            if (next.key) knobs_->set(CODECAPI_AVEncVideoForceKeyFrame, 1);
            const HRESULT hr = mft_->ProcessInput(0, next.sample.Get(), 0);
            if (hr == MF_E_NOTACCEPTING) return; /* бывает, что он поторопился: попробуем в следующий раз */
            if (FAILED(hr)) {
                broken_ = hr;
                return;
            }
            wants_--;
            queue_.pop_front();
        }
    }

    void news(IMFAsyncResult *result) {
        ComPtr<IMFMediaEvent> event;
        MediaEventType what = MEUnknown;
        HRESULT status = S_OK, hr = events_->EndGetEvent(result, &event);
        if (SUCCEEDED(hr)) hr = event->GetType(&what);
        if (SUCCEEDED(hr)) hr = event->GetStatus(&status);
        if (SUCCEEDED(hr)) hr = status;
        if (SUCCEEDED(hr)) {
            try {
                std::lock_guard<std::mutex> hold(lock_);
                if (what == METransformNeedInput) wants_++, feed();
                else if (what == METransformHaveOutput) {
                    hr = pull(mft_.Get(), unpack_);
                    if (hr == S_OK) given++, knobs_->spend(thrift_.see(unpack_));
                } else if (what == METransformDrainComplete) drained_.set();
                else if (what == MEError) hr = E_FAIL;
            } catch (const Fail &fail) {
                hr = fail.code;
            }
        }
        if (SUCCEEDED(hr)) hr = events_->BeginGetEvent(news_.Get(), nullptr);
        if (FAILED(hr)) {
            broken_ = hr;
            drained_.set();
        }
    }

    Painter &painter_;
    const Shape shape_;
    ComPtr<IMFActivate> found_;
    Unpack unpack_;
    Thrift thrift_;
    ComPtr<IMFTransform> mft_;
    ComPtr<IMFMediaEventGenerator> events_;
    ComPtr<IMFDXGIDeviceManager> manager_;
    ComPtr<IMFVideoSampleAllocatorEx> pool_;
    std::unique_ptr<Knobs> knobs_;
    ComPtr<News> news_;
    std::map<std::pair<ID3D11Texture2D *, UINT>, Planes> planes_;
    std::mutex lock_;
    std::deque<Next> queue_;
    int wants_ = 0;
    int64_t next_key_ = 0;
    bool want_key_ = true;
    std::atomic<HRESULT> broken_{S_OK};
    Signal drained_{true};
};

/* --- процессор --------------------------------------------------------------------------------------------- */

/* Кадр возвращается из видеокарты в память, и его сжимает Microsoft H.264. Тяжело, зато есть на любом компьютере. */
class HandPress final : public Press {
public:
    HandPress(Painter &painter, const Shape &shape, Take take)
        : painter_(painter), shape_(shape), unpack_(shape.fps, std::move(take)), thrift_(shape), lumas_(painter.gpu, 2),
          chromas_(painter.gpu, 2) {
        need(CoCreateInstance(CLSID_CMSH264EncoderMFT, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&mft_)), "software encoder");
        name = "Microsoft H.264";
        knobs_ = std::make_unique<Knobs>(mft_.Get());
        knobs_->usual(shape_, false);
        agree(mft_.Get(), shape_);
        unpack_.header(mft_.Get());
        start(mft_.Get());
        luma_.shape(painter.gpu->device.Get(), shape.width, shape.height, DXGI_FORMAT_R8_UNORM);
        chroma_.shape(painter.gpu->device.Get(), shape.width / 2, shape.height / 2, DXGI_FORMAT_R8G8_UNORM);
        worker_ = std::thread([this] { work(); });
    }

    ~HandPress() override { stop(); }

    bool put(const Sheet &picture, int64_t number, bool key) override {
        if (FAILED(broken_)) throw Fail{"software encoder", broken_};
        want_key_ |= key || number >= next_key_;
        {
            std::lock_guard<std::mutex> hold(lock_);
            if (queue_.size() >= 6) return false;
        }
        if (want_key_) keys_.push_back(number), next_key_ = number + shape_.fps * KEYS, want_key_ = false;
        painter_.film(picture, shape_.width, shape_.height, luma_.target.Get(), chroma_.target.Get());
        lumas_.put(luma_.texture.Get(), number);
        chromas_.put(chroma_.texture.Get(), number);
        collect(false);
        return true;
    }

    void finish() override {
        while (collect(true)) {}
        stop();
    }

private:
    struct Next {
        ComPtr<IMFSample> sample;
        bool key = false;
    };

    bool collect(bool all) {
        ComPtr<IMFMediaBuffer> buffer;
        ComPtr<IMFSample> sample;
        BYTE *data = nullptr;
        int64_t number = 0;
        const UINT size = shape_.width * shape_.height * 3 / 2;
        const bool fine = lumas_.take([&](const D3D11_MAPPED_SUBRESOURCE &from, int64_t when) {
            number = when;
            need(MFCreateMemoryBuffer(size, &buffer), "frame memory");
            need(buffer->Lock(&data, nullptr, nullptr), "frame memory");
            copy(data, from, shape_.height);
        }, all);
        if (!fine) return false;
        chromas_.take([&](const D3D11_MAPPED_SUBRESOURCE &from, int64_t) {
            copy(data + (size_t)shape_.width * shape_.height, from, shape_.height / 2);
        }, all);
        buffer->Unlock();
        buffer->SetCurrentLength(size);
        need(MFCreateSample(&sample), "frame memory");
        sample->AddBuffer(buffer.Get());
        sample->SetSampleTime(number * SECOND / shape_.fps);
        sample->SetSampleDuration(SECOND / shape_.fps);
        const bool key = !keys_.empty() && keys_.front() <= number;
        if (key) keys_.pop_front();
        std::lock_guard<std::mutex> hold(lock_);
        queue_.push_back({std::move(sample), key});
        ready_.notify_one();
        return true;
    }

    void copy(BYTE *to, const D3D11_MAPPED_SUBRESOURCE &from, UINT rows) const {
        for (UINT y = 0; y < rows; y++) memcpy(to + (size_t)y * shape_.width, (const BYTE *)from.pData + (size_t)y * from.RowPitch, shape_.width);
    }

    void work() {
        CoInitializeEx(nullptr, COINIT_MULTITHREADED);
        try {
            for (;;) {
                Next next;
                {
                    std::unique_lock<std::mutex> hold(lock_);
                    ready_.wait(hold, [this] { return over_ || !queue_.empty(); });
                    if (queue_.empty()) break;
                    next = std::move(queue_.front());
                    queue_.pop_front();
                }
                if (next.key) knobs_->set(CODECAPI_AVEncVideoForceKeyFrame, 1);
                HRESULT hr;
                while ((hr = mft_->ProcessInput(0, next.sample.Get(), 0)) == MF_E_NOTACCEPTING) drink();
                need(hr, "software input");
                drink();
            }
            mft_->ProcessMessage(MFT_MESSAGE_NOTIFY_END_OF_STREAM, 0);
            mft_->ProcessMessage(MFT_MESSAGE_COMMAND_DRAIN, 0);
            drink();
        } catch (const Fail &fail) {
            broken_ = fail.code;
        }
        CoUninitialize();
    }

    void drink() {
        HRESULT hr;
        while (SUCCEEDED(hr = pull(mft_.Get(), unpack_))) {
            if (hr == S_OK) given++, knobs_->spend(thrift_.see(unpack_));
        }
        if (hr != MF_E_TRANSFORM_NEED_MORE_INPUT) throw Fail{"software output", hr};
    }

    void stop() {
        {
            std::lock_guard<std::mutex> hold(lock_);
            over_ = true;
        }
        ready_.notify_one();
        if (worker_.joinable()) worker_.join();
    }

    Painter &painter_;
    const Shape shape_;
    Unpack unpack_;
    Thrift thrift_;
    ComPtr<IMFTransform> mft_;
    std::unique_ptr<Knobs> knobs_;
    Sheet luma_, chroma_;
    Back lumas_, chromas_;
    std::deque<int64_t> keys_;
    int64_t next_key_ = 0;
    bool want_key_ = true, over_ = false;
    std::mutex lock_;
    std::condition_variable ready_;
    std::deque<Next> queue_;
    std::atomic<HRESULT> broken_{S_OK};
    std::thread worker_;
};

}  // namespace

std::string card_press(const Gpu &gpu) {
    const ComPtr<IMFActivate> found = find_card(gpu.luid);
    return found ? title(found.Get()) : "";
}

std::unique_ptr<Press> open_press(Painter &painter, const Shape &shape, bool card, Press::Take take) {
    if (card) {
        const ComPtr<IMFActivate> found = find_card(painter.gpu->luid);
        if (found) {
            try {
                return std::make_unique<CardPress>(painter, shape, take, found);
            } catch (const Fail &fail) {
                say("trouble %s %08lx", fail.where, (unsigned long)fail.code);
            }
        }
    }
    return std::make_unique<HandPress>(painter, shape, std::move(take));
}
