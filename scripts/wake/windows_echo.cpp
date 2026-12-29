// What the echo canceller that comes with Windows (the Voice Capture DSP) makes of a microphone. For `over.py ways`.
//
//     cl /O2 /EHsc /std:c++17 windows_echo.cpp
//     windows_echo.exe <microphone> <played> <left>
//
// The three are files of plain 16 bit numbers, one channel at 16 kHz. NEXUS does not use this: it is here so that the
// numbers in `README.md` can be measured again. It works on two sounds that it is given, so no sound card is needed.

#include <windows.h>
#include <dmo.h>
#include <mediaobj.h>
#include <mmreg.h>
#include <propsys.h>
#include <uuids.h>
#include <wmcodecdsp.h>
#include <wrl/client.h>

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <vector>

#pragma comment(lib, "dmoguids.lib")
#pragma comment(lib, "msdmo.lib")
#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "strmiids.lib")
#pragma comment(lib, "wmcodecdspuuid.lib")

using Microsoft::WRL::ComPtr;

constexpr int RATE = 16000, STEP = RATE / 100;  // 10 ms

void check(HRESULT result, const char* what) {
    if (FAILED(result)) {
        std::fprintf(stderr, "%s failed: 0x%08lx\n", what, static_cast<unsigned long>(result));
        std::exit(1);
    }
}

class Buffer : public IMediaBuffer {
public:
    explicit Buffer(DWORD most) : bytes_(most) {}
    STDMETHODIMP QueryInterface(REFIID id, void** out) override {
        if (id != __uuidof(IUnknown) && id != IID_IMediaBuffer) return *out = nullptr, E_NOINTERFACE;
        AddRef();
        return *out = static_cast<IMediaBuffer*>(this), S_OK;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ++count_; }
    STDMETHODIMP_(ULONG) Release() override {
        const ULONG left = --count_;
        if (!left) delete this;
        return left;
    }
    STDMETHODIMP SetLength(DWORD length) override { return length_ = length, S_OK; }
    STDMETHODIMP GetMaxLength(DWORD* most) override { return *most = static_cast<DWORD>(bytes_.size()), S_OK; }
    STDMETHODIMP GetBufferAndLength(BYTE** bytes, DWORD* length) override {
        if (bytes) *bytes = bytes_.data();
        if (length) *length = length_;
        return S_OK;
    }

private:
    std::vector<BYTE> bytes_;
    DWORD length_ = 0;
    ULONG count_ = 1;
};

std::vector<short> read(const char* name) {
    std::ifstream file(name, std::ios::binary | std::ios::ate);
    std::vector<short> sound(static_cast<size_t>(file.tellg()) / 2);
    file.seekg(0);
    file.read(reinterpret_cast<char*>(sound.data()), sound.size() * 2);
    return sound;
}

void give(IMediaObject* dsp, DWORD stream, const short* sound, REFERENCE_TIME when) {
    ComPtr<Buffer> buffer;
    buffer.Attach(new Buffer(STEP * 2));
    BYTE* bytes = nullptr;
    buffer->GetBufferAndLength(&bytes, nullptr);
    std::memcpy(bytes, sound, STEP * 2);
    buffer->SetLength(STEP * 2);
    const DWORD known = DMO_INPUT_DATA_BUFFERF_SYNCPOINT | DMO_INPUT_DATA_BUFFERF_TIME | DMO_INPUT_DATA_BUFFERF_TIMELENGTH;
    check(dsp->ProcessInput(stream, buffer.Get(), known, when, 100000), "ProcessInput");
}

void set(IPropertyStore* settings, const PROPERTYKEY& key, VARTYPE type, LONG value) {
    PROPVARIANT wanted;
    PropVariantInit(&wanted);
    wanted.vt = type;
    if (type == VT_BOOL) wanted.boolVal = value ? VARIANT_TRUE : VARIANT_FALSE;
    else wanted.lVal = value;
    check(settings->SetValue(key, wanted), "SetValue");
}

int main(int count, char** names) {
    if (count != 4) return 2;
    const auto heard = read(names[1]);
    auto played = read(names[2]);
    played.resize(heard.size());

    check(CoInitializeEx(nullptr, COINIT_MULTITHREADED), "CoInitializeEx");
    ComPtr<IMediaObject> dsp;
    check(CoCreateInstance(CLSID_CWMAudioAEC, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&dsp)), "CoCreateInstance");
    ComPtr<IPropertyStore> settings;
    check(dsp.As(&settings), "IPropertyStore");
    set(settings.Get(), MFPKEY_WMAAECMA_SYSTEM_MODE, VT_I4, SINGLE_CHANNEL_AEC);
    set(settings.Get(), MFPKEY_WMAAECMA_DMO_SOURCE_MODE, VT_BOOL, FALSE);  // it is given both sounds
    set(settings.Get(), MFPKEY_WMAAECMA_FEATURE_MODE, VT_BOOL, TRUE);
    set(settings.Get(), MFPKEY_WMAAECMA_FEATR_ECHO_LENGTH, VT_I4, 512);  // milliseconds: nobody knows how late it is

    WAVEFORMATEX form{WAVE_FORMAT_PCM, 1, RATE, RATE * 2, 2, 16, 0};
    DMO_MEDIA_TYPE type;
    check(MoInitMediaType(&type, sizeof(form)), "MoInitMediaType");
    type.majortype = MEDIATYPE_Audio;
    type.subtype = MEDIASUBTYPE_PCM;
    type.formattype = FORMAT_WaveFormatEx;
    type.bFixedSizeSamples = TRUE;
    type.lSampleSize = 2;
    std::memcpy(type.pbFormat, &form, sizeof(form));
    check(dsp->SetInputType(0, &type, 0), "SetInputType of the microphone");
    check(dsp->SetInputType(1, &type, 0), "SetInputType of what was played");
    check(dsp->SetOutputType(0, &type, 0), "SetOutputType");
    check(dsp->AllocateStreamingResources(), "AllocateStreamingResources");

    std::vector<short> left;
    for (size_t at = 0; at + STEP <= heard.size(); at += STEP) {
        const REFERENCE_TIME when = static_cast<REFERENCE_TIME>(at) * 10'000'000 / RATE;
        give(dsp.Get(), 0, heard.data() + at, when);
        give(dsp.Get(), 1, played.data() + at, when);
        DMO_OUTPUT_DATA_BUFFER out{};
        do {
            ComPtr<Buffer> buffer;
            buffer.Attach(new Buffer(RATE * 2));
            out = {buffer.Get(), 0, 0, 0};
            DWORD status = 0;
            const HRESULT result = dsp->ProcessOutput(0, 1, &out, &status);
            check(result, "ProcessOutput");
            BYTE* bytes = nullptr;
            DWORD length = 0;
            buffer->GetBufferAndLength(&bytes, &length);
            if (result == S_OK) left.insert(left.end(), reinterpret_cast<short*>(bytes), reinterpret_cast<short*>(bytes) + length / 2);
        } while (out.dwStatus & DMO_OUTPUT_DATA_BUFFERF_INCOMPLETE);
    }
    std::printf("%zu numbers in, %zu out\n", heard.size(), left.size());
    left.resize(heard.size());
    std::ofstream(names[3], std::ios::binary).write(reinterpret_cast<const char*>(left.data()), left.size() * 2);
    MoFreeMediaType(&type);
    dsp.Reset();
    settings.Reset();
    CoUninitialize();
}
