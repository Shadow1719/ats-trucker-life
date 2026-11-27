// 0.8.78 research: ATS renders the world on one D3D11 device and presents through another ("DXGI display backend"),
// and SPF hands us the display one. Do two devices of one process share the device vtable (so a CreateTexture2D /
// CreatePixelShader wrapper put on one sees the other's calls - and tells us its device pointer)? And their contexts?
// Build: cl /std:c++20 /EHsc two_devices_probe.cpp d3d11.lib   Run: two_devices_probe.exe [warp|hw]
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d11.h>
#include <cstdio>
#include <cstring>

namespace {
using CreateTex2D = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*, const D3D11_TEXTURE2D_DESC*, const D3D11_SUBRESOURCE_DATA*, ID3D11Texture2D**);
CreateTex2D o_tex = nullptr;
ID3D11Device* seen[8] = {};
int n_seen = 0;
HRESULT STDMETHODCALLTYPE my_tex(ID3D11Device* d, const D3D11_TEXTURE2D_DESC* desc, const D3D11_SUBRESOURCE_DATA* init, ID3D11Texture2D** out) {
  bool known = false;
  for (int i = 0; i < n_seen; ++i) known = known || seen[i] == d;
  if (!known && n_seen < 8) seen[n_seen++] = d;
  return o_tex(d, desc, init, out);
}
}  // namespace

int main(int argc, char** argv) {
  const D3D_DRIVER_TYPE type = argc > 1 && std::strcmp(argv[1], "hw") == 0 ? D3D_DRIVER_TYPE_HARDWARE : D3D_DRIVER_TYPE_WARP;
  ID3D11Device *a = nullptr, *b = nullptr;
  ID3D11DeviceContext *ca = nullptr, *cb = nullptr;
  if (FAILED(D3D11CreateDevice(nullptr, type, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &a, nullptr, &ca)) ||
      FAILED(D3D11CreateDevice(nullptr, type, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &b, nullptr, &cb))) {
    std::printf("no devices\n");
    return 2;
  }
  void** va = *reinterpret_cast<void***>(a);
  void** vb = *reinterpret_cast<void***>(b);
  MEMORY_BASIC_INFORMATION mbi{};
  VirtualQuery(va, &mbi, sizeof mbi);
  std::printf("device vtables: A %p  B %p  -> %s (A's table: protect 0x%lx, %s)\n", (void*)va, (void*)vb,
              va == vb ? "SHARED" : "one per device", mbi.Protect, mbi.Type == MEM_IMAGE ? "in an image (d3d11.dll)" : "heap");
  std::printf("context vtables: A %p  B %p  -> %s\n", (void*)*reinterpret_cast<void***>(ca), (void*)*reinterpret_cast<void***>(cb),
              *reinterpret_cast<void***>(ca) == *reinterpret_cast<void***>(cb) ? "SHARED" : "one per context");
  // wrap CreateTexture2D on A's table only; create a texture on each device
  DWORD old = 0;
  VirtualProtect(&va[5], sizeof(void*), PAGE_READWRITE, &old);
  o_tex = reinterpret_cast<CreateTex2D>(va[5]);
  va[5] = reinterpret_cast<void*>(&my_tex);
  VirtualProtect(&va[5], sizeof(void*), old, &old);
  D3D11_TEXTURE2D_DESC d{};
  d.Width = 16; d.Height = 16; d.MipLevels = 1; d.ArraySize = 1; d.Format = DXGI_FORMAT_R8G8B8A8_UNORM; d.SampleDesc.Count = 1;
  d.Usage = D3D11_USAGE_DEFAULT; d.BindFlags = D3D11_BIND_SHADER_RESOURCE;
  ID3D11Texture2D *ta = nullptr, *tb = nullptr;
  a->CreateTexture2D(&d, nullptr, &ta);
  b->CreateTexture2D(&d, nullptr, &tb);
  std::printf("the wrapper on A's table saw %d device(s): %s\n", n_seen,
              n_seen == 2 ? "A and B - one wrapper finds the other device" : n_seen == 1 ? (seen[0] == a ? "only A" : "only B") : "none");
  return 0;
}
