// Preview of the glass pass (look_more.hpp ps_glass) on a real picture, on WARP: in.raw (RGBA8, sRGB) + its size ->
// out_<stage>.raw. Depth: the bottom 28 % is the cab (1 m), the rest is seen through the glass (60 m).
// Usage: glass_preview.exe in.raw W H outdir
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d11.h>
#include <d3d11_1.h>
#include <d3dcompiler.h>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <fstream>
#include <mutex>
#include <sstream>
#include <string>
#include <vector>

namespace {
void log_line(const char*, const std::string&) {}
#include "look_passes.hpp"
}  // namespace

int main(int argc, char** argv) {
  if (argc < 5) return 2;
  const UINT W = (UINT)std::atoi(argv[2]), H = (UINT)std::atoi(argv[3]);
  std::vector<unsigned char> img(W * H * 4);
  { FILE* f = std::fopen(argv[1], "rb"); if (!f) return 3; std::fread(img.data(), 1, img.size(), f); std::fclose(f); }
  ID3D11Device* dev = nullptr; ID3D11DeviceContext* ctx = nullptr;
  D3D_FEATURE_LEVEL want[] = {D3D_FEATURE_LEVEL_11_0};
  if (FAILED(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0, want, 1, D3D11_SDK_VERSION, &dev, nullptr, &ctx))) return 4;
  auto mk = [&](UINT w, UINT h, DXGI_FORMAT f, UINT bind, const void* data, UINT pitch) {
    D3D11_TEXTURE2D_DESC d{w, h, 1, 1, f, {1, 0}, D3D11_USAGE_DEFAULT, bind, 0, 0};
    D3D11_SUBRESOURCE_DATA s{data, pitch, 0};
    ID3D11Texture2D* t = nullptr; dev->CreateTexture2D(&d, data ? &s : nullptr, &t); return t;
  };
  std::vector<float> a0(W * H * 4, 0.0f);
  for (UINT y = 0; y < H; ++y) for (UINT x = 0; x < W; ++x) a0[(y * W + x) * 4 + 3] = y > H * 0.72f ? 1.0f : 60.0f;
  ID3D11Texture2D* attr = mk(W, H, DXGI_FORMAT_R32G32B32A32_FLOAT, D3D11_BIND_SHADER_RESOURCE, a0.data(), W * 16);
  ID3D11ShaderResourceView* attr_srv = nullptr; dev->CreateShaderResourceView(attr, nullptr, &attr_srv);
  ID3D11Texture2D* ldr = mk(W, H, DXGI_FORMAT_R8G8B8A8_UNORM_SRGB, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE, img.data(), W * 4);
  ID3D11RenderTargetView* rv_ldr = nullptr; dev->CreateRenderTargetView(ldr, nullptr, &rv_ldr);
  ID3D11Texture2D* other = mk(W, H, DXGI_FORMAT_R8G8B8A8_UNORM, D3D11_BIND_RENDER_TARGET, nullptr, 0);
  ID3D11RenderTargetView* rv_other = nullptr; dev->CreateRenderTargetView(other, nullptr, &rv_other);
  ID3D11Texture2D* read = nullptr;
  { D3D11_TEXTURE2D_DESC d{W, H, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM_SRGB, {1, 0}, D3D11_USAGE_STAGING, 0, D3D11_CPU_ACCESS_READ, 0}; dev->CreateTexture2D(&d, nullptr, &read); }
  ao::set_device(dev);
  ao::g_attr_srv = attr_srv; attr_srv->AddRef(); ao::g_attr_tex = attr; attr->AddRef();   // what the G-buffer hook would have made
  ao::g_lights_w = W; ao::g_lights_h = H;
  const float ty = 0.45f, tx = ty * W / H;
  ao::g_fi.ray = true; ao::g_fi.es_ray[0] = tx; ao::g_fi.es_ray[1] = -ty; ao::g_fi.es_ray[2] = -2 * tx; ao::g_fi.es_ray[3] = 2 * ty;
  ao::handle("on");
  ao::handle("set ao=0 grade=0 taa=0 motion_blur=0 atmosphere=0 flash=0 split=0 glass=1");
  ao::Feed fi; fi.cam = true; fi.interior = true; ao::set_feed(fi);
  struct Stage { const char* name; float fog, ice; } st[] = {{"fog_full", 1, 0}, {"fog_clearing", 0.45f, 0}, {"ice_full", 0, 1}, {"ice_defrosting", 0, 0.5f}, {"fog_light", 0.25f, 0}};
  for (const auto& s : st) {
    ctx->UpdateSubresource(ldr, 0, nullptr, img.data(), W * 4, 0);
    { std::lock_guard<std::mutex> lk(ao::g_glass_mu); ao::g_glass_out.fog_ws = ao::g_glass_out.fog_side = s.fog; ao::g_glass_out.ice_ws = ao::g_glass_out.ice_side = s.ice; ao::g_glass_out.active = true; }
    ao::on_rt(ctx, 1, &rv_ldr, nullptr);
    ctx->OMSetRenderTargets(1, &rv_ldr, nullptr);
    ao::on_rt(ctx, 1, &rv_other, nullptr);
    ctx->CopyResource(read, ldr);
    D3D11_MAPPED_SUBRESOURCE m{};
    ctx->Map(read, 0, D3D11_MAP_READ, 0, &m);
    std::string out = std::string(argv[4]) + "\\out_" + s.name + ".raw";
    FILE* f = std::fopen(out.c_str(), "wb");
    for (UINT y = 0; y < H; ++y) std::fwrite(static_cast<const char*>(m.pData) + m.RowPitch * y, 1, W * 4, f);
    std::fclose(f);
    ctx->Unmap(read, 0);
    std::printf("%s\n", out.c_str());
  }
  return 0;
}
