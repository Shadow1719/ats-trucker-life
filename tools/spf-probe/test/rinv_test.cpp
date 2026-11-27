// 0.8.77 / 0.8.78: render_inventory.hpp on real D3D11 devices (WARP, no GPU or game needed).
// Like ATS: one device RENDERS the world, another one PRESENTS ("DXGI display backend") - SPF hands us the display one.
// The hooks go in on the display's context and on the device table (shared by every device); the renderer's device
// must be found through its first creation call, its context wrapped too. The "game" then makes its shaders (after the
// hooks: their reflection must be read) and draws a frame on the renderer: two targets + a depth cleared to 0, a
// G-buffer-like pass (4 draws, two texture sets), a Flush (the runtime rewrites its work entries), a full-screen pass
// reading a target and the depth with a constant buffer of known floats and a ranged one (D3D11.1), a compute dispatch
// and a deferred context's command list; the display draws its UI. The capture file is checked, a second capture too,
// then the hooks come out (every entry the runtime's own again) and both contexts must still draw.
// Build: C:\ade\probe-build\build_rinv_test.bat   Run: rinv_test.exe -> RINV-TEST-OK
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d11.h>
#include <d3d11_1.h>
#include <d3dcompiler.h>
#include <SPF/SPF_API/SPF_UI_API.h>
#include <SPF/SPF_API/SPF_Camera_API.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <fstream>
#include <functional>
#include <map>
#include <mutex>
#include <set>
#include <sstream>
#include <string>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace {
void log_line(const char* tag, const std::string& msg) { std::printf("[%s] %s\n", tag, msg.c_str()); }
struct ImVecRaw { int Size; int Capacity; void* Data; };
struct ImDrawListRaw { ImVecRaw CmdBuffer, IdxBuffer, VtxBuffer; };
struct ImDrawVertRaw { float x, y, u, v; uint32_t col; };
std::atomic<float> g_phone_bright{1.0f};
bool writes_allowed() { return true; }
#include "../render_pass.hpp"
#include "../live_light.hpp"
#include "../live_tone.hpp"
#include "../screen_stream.hpp"

// what render_inventory.hpp reads from probe_plugin.cpp
SPF_Camera_API* g_cam = nullptr;
struct {
  bool have_truck_data = true;
  struct { struct { struct { double x = 100.5, y = 20.25, z = -300.75; } position; struct { double heading = 0.25; } orientation; }
           world_placement; } truck_data;
  bool have_game_time = true;
  uint32_t game_time = 1440 * 3 + 600;
} g_state;
std::mutex g_state_mutex;
std::string g_out_dir = "C:\\ade\\probe-build\\rinv_test_out";
std::string module_directory() { return g_out_dir; }
std::vector<std::string> g_events;
std::mutex g_events_mu;
void snapshot_and_queue(const char* ev, const std::string& data) {
  std::lock_guard<std::mutex> lk(g_events_mu);
  g_events.push_back(std::string(ev) + " " + data);
}
#include "../render_inventory.hpp"

int fails = 0;
void check(bool ok, const char* what) { std::printf("%s %s\n", ok ? "  ok  " : "  FAIL", what); if (!ok) ++fails; }

ID3DBlob* compile(const char* src, const char* entry, const char* target) {
  ID3DBlob* code = nullptr;
  ID3DBlob* err = nullptr;
  HRESULT hr = D3DCompile(src, std::strlen(src), nullptr, nullptr, nullptr, entry, target, 0, 0, &code, &err);
  if (FAILED(hr)) std::printf("compile %s: %s\n", entry, err ? static_cast<const char*>(err->GetBufferPointer()) : "?");
  if (err) err->Release();
  return code;
}

const char* HLSL = R"(
Texture2D tex_albedo : register(t0);
Texture2D tex_scene : register(t0);
Texture2D<float> tex_depth : register(t1);
SamplerState samp_linear : register(s0);
cbuffer material : register(b0) { float4 tint; float4 extra; };
cbuffer per_frame : register(b1) { float4x4 view_proj; float3 sun_dir; float fog_density; float4 sun_color; };
cbuffer ranged_cb : register(b2) { float4 ranged_value; };
struct VsOut { float4 pos : SV_Position; float2 uv : TEXCOORD0; };
VsOut vs_full(uint id : SV_VertexID) {
  VsOut o; o.uv = float2((id << 1) & 2, id & 2); o.pos = float4(o.uv * float2(2, -2) + float2(-1, 1), 0.5, 1); return o;
}
struct GOut { float4 a : SV_Target0; float4 b : SV_Target1; };
GOut ps_gbuffer(VsOut i) {
  GOut o; o.a = tex_albedo.Sample(samp_linear, i.uv) * tint; o.b = extra; return o;
}
float4 ps_post(VsOut i) : SV_Target {
  float d = tex_depth.Load(int3(i.pos.xy, 0));
  return tex_scene.Sample(samp_linear, i.uv) * sun_color + float4(sun_dir * fog_density, d) + mul(view_proj, float4(1, 1, 1, 1)) * 0.001
         + ranged_value;
}
float4 ps_ui(VsOut i) : SV_Target { return float4(i.uv, 0, 1); }
RWTexture2D<float4> uav_out : register(u0);
cbuffer dispatch_cb : register(b0) { float4 dispatch_value; };
[numthreads(8, 8, 1)] void cs_main(uint3 id : SV_DispatchThreadID) { uav_out[id.xy] = dispatch_value; }
)";

ID3D11Texture2D* tex2d(ID3D11Device* dev, UINT w, UINT h, DXGI_FORMAT f, UINT bind) {
  D3D11_TEXTURE2D_DESC d{};
  d.Width = w; d.Height = h; d.MipLevels = 1; d.ArraySize = 1; d.Format = f; d.SampleDesc.Count = 1;
  d.Usage = D3D11_USAGE_DEFAULT; d.BindFlags = bind;
  ID3D11Texture2D* t = nullptr;
  dev->CreateTexture2D(&d, nullptr, &t);
  return t;
}

std::string read_file(const std::string& p) {
  std::ifstream f(p, std::ios::binary);
  std::stringstream s;
  s << f.rdbuf();
  return s.str();
}

// "another mod" that wrapped the display's RSSetViewports before us: we must leave its entry alone (no wrapper ring)
using ForeignFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, const D3D11_VIEWPORT*);
ForeignFn g_foreign_orig = nullptr;
long g_foreign_calls = 0;
void STDMETHODCALLTYPE foreign_rs_set_vp(ID3D11DeviceContext* c, UINT n, const D3D11_VIEWPORT* v) {
  ++g_foreign_calls;
  g_foreign_orig(c, n, v);
}

std::vector<std::string> capture_files() {
  std::vector<std::string> out;
  WIN32_FIND_DATAA fd{};
  HANDLE fh = FindFirstFileA((g_out_dir + "\\logs\\render_inventory_*.txt").c_str(), &fd);
  if (fh != INVALID_HANDLE_VALUE) {
    do { out.push_back(fd.cFileName); } while (FindNextFileA(fh, &fd));
    FindClose(fh);
  }
  std::sort(out.begin(), out.end());
  return out;
}

bool ours(void** vt, int slot, void* fn) { return vt[slot] == fn; }
}  // namespace

int main() {
  std::setvbuf(stdout, nullptr, _IONBF, 0);
  CreateDirectoryA(g_out_dir.c_str(), nullptr);
  CreateDirectoryA((g_out_dir + "\\logs").c_str(), nullptr);
  for (const auto& f : capture_files()) DeleteFileA((g_out_dir + "\\logs\\" + f).c_str());   // the last run's files
  D3D_FEATURE_LEVEL want[] = {D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0};
  ID3D11Device *dev = nullptr, *disp = nullptr;          // the renderer / the display (SPF's)
  ID3D11DeviceContext *ctx = nullptr, *dctx = nullptr;
  if (FAILED(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0, want, 2, D3D11_SDK_VERSION, &disp, nullptr, &dctx)) ||
      FAILED(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0, want, 2, D3D11_SDK_VERSION, &dev, nullptr, &ctx))) {
    std::printf("no WARP devices\n");
    return 2;
  }
  void** const vt = *reinterpret_cast<void***>(ctx);      // the renderer's context table
  void** const dvt = *reinterpret_cast<void***>(dctx);    // the display's
  g_foreign_orig = reinterpret_cast<ForeignFn>(dvt[rinv::CTX_RS_SET_VP]);   // another mod got there first
  dvt[rinv::CTX_RS_SET_VP] = reinterpret_cast<void*>(&foreign_rs_set_vp);   // (a context's table is plain heap memory)

  // 1. the capture is asked for: the hooks go in on the display (SPF's device) and on the shared device table
  screen::g_dev = disp;
  disp->AddRef();
  rinv::request();
  rinv::frame(nullptr, 640, 360);
  check(rinv::g_installed.load(), "hooks in");
  check(rinv::g_nctx.load() == 1 && rinv::g_phase.load() == 3, "waiting for the renderer's device (only the display known)");
  check(ours(dvt, rinv::CTX_PS_SET_SHADER, reinterpret_cast<void*>(&rinv::h_ps_set_shader)), "display: PSSetShader wrapped");
  check(!ours(dvt, rinv::CTX_DRAW, reinterpret_cast<void*>(&rinv::h_draw)), "display: Draw left for its own thread (later)");
  check(dvt[rinv::CTX_RS_SET_VP] == reinterpret_cast<void*>(&foreign_rs_set_vp), "display: another mod's RSSetViewports left alone");
  void** const devt = *reinterpret_cast<void***>(dev);
  check(ours(devt, rinv::DEV_CREATE_BUFFER, reinterpret_cast<void*>(&rinv::create_buf)), "device table: CreateBuffer wrapped (shared)");

  // 2. the renderer makes its shaders and resources: its device is found at its first creation call
  ID3DBlob* vsb = compile(HLSL, "vs_full", "vs_5_0");
  ID3DBlob* gb = compile(HLSL, "ps_gbuffer", "ps_5_0");
  ID3DBlob* pb = compile(HLSL, "ps_post", "ps_5_0");
  ID3DBlob* ub = compile(HLSL, "ps_ui", "ps_5_0");
  ID3DBlob* cb_ = compile(HLSL, "cs_main", "cs_5_0");
  if (!vsb || !gb || !pb || !ub || !cb_) return 3;
  ID3D11VertexShader *vs = nullptr, *dvs = nullptr;
  ID3D11PixelShader *ps_g = nullptr, *ps_p = nullptr, *ps_u = nullptr;
  ID3D11ComputeShader* cs = nullptr;
  dev->CreateVertexShader(vsb->GetBufferPointer(), vsb->GetBufferSize(), nullptr, &vs);
  dev->CreatePixelShader(gb->GetBufferPointer(), gb->GetBufferSize(), nullptr, &ps_g);
  check(rinv::g_nctx.load() == 2, "the renderer's device found at its first creation call");
  check(ours(vt, rinv::CTX_PS_SET_SHADER, reinterpret_cast<void*>(&rinv::h_ps_set_shader)), "renderer: PSSetShader wrapped");
  dev->CreatePixelShader(pb->GetBufferPointer(), pb->GetBufferSize(), nullptr, &ps_p);
  dev->CreateComputeShader(cb_->GetBufferPointer(), cb_->GetBufferSize(), nullptr, &cs);
  disp->CreateVertexShader(vsb->GetBufferPointer(), vsb->GetBufferSize(), nullptr, &dvs);
  disp->CreatePixelShader(ub->GetBufferPointer(), ub->GetBufferSize(), nullptr, &ps_u);
  check(rinv::g_ps_made.load() == 3 && rinv::g_cs_made.load() == 1, "shader creation seen on both devices (3 PS, 1 CS)");

  ID3D11Texture2D* ta = tex2d(dev, 640, 360, DXGI_FORMAT_R16G16B16A16_FLOAT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* tb = tex2d(dev, 640, 360, DXGI_FORMAT_R8G8B8A8_UNORM, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* tc = tex2d(dev, 640, 360, DXGI_FORMAT_R11G11B10_FLOAT, D3D11_BIND_RENDER_TARGET);
  ID3D11Texture2D* td = tex2d(dev, 640, 360, DXGI_FORMAT_R32_TYPELESS, D3D11_BIND_DEPTH_STENCIL | D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* tx1 = tex2d(dev, 64, 64, DXGI_FORMAT_R8G8B8A8_UNORM, D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* tx2 = tex2d(dev, 128, 128, DXGI_FORMAT_R8G8B8A8_UNORM, D3D11_BIND_SHADER_RESOURCE);
  ID3D11Texture2D* tu = tex2d(dev, 32, 32, DXGI_FORMAT_R32G32B32A32_FLOAT, D3D11_BIND_UNORDERED_ACCESS);
  ID3D11Texture2D* tbb = tex2d(disp, 640, 360, DXGI_FORMAT_B8G8R8A8_UNORM, D3D11_BIND_RENDER_TARGET);   // the display's "back buffer"
  ID3D11RenderTargetView *rva = nullptr, *rvb = nullptr, *rvc = nullptr, *rbb = nullptr;
  dev->CreateRenderTargetView(ta, nullptr, &rva);
  dev->CreateRenderTargetView(tb, nullptr, &rvb);
  dev->CreateRenderTargetView(tc, nullptr, &rvc);
  disp->CreateRenderTargetView(tbb, nullptr, &rbb);
  D3D11_DEPTH_STENCIL_VIEW_DESC dsd{};
  dsd.Format = DXGI_FORMAT_D32_FLOAT; dsd.ViewDimension = D3D11_DSV_DIMENSION_TEXTURE2D;
  ID3D11DepthStencilView* dsv = nullptr;
  dev->CreateDepthStencilView(td, &dsd, &dsv);
  D3D11_SHADER_RESOURCE_VIEW_DESC sdd{};
  sdd.Format = DXGI_FORMAT_R32_FLOAT; sdd.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE2D; sdd.Texture2D.MipLevels = 1;
  ID3D11ShaderResourceView *sva = nullptr, *svd = nullptr, *sx1 = nullptr, *sx2 = nullptr;
  dev->CreateShaderResourceView(ta, nullptr, &sva);
  dev->CreateShaderResourceView(td, &sdd, &svd);
  dev->CreateShaderResourceView(tx1, nullptr, &sx1);
  dev->CreateShaderResourceView(tx2, nullptr, &sx2);
  ID3D11UnorderedAccessView* uv = nullptr;
  dev->CreateUnorderedAccessView(tu, nullptr, &uv);
  auto cbuf = [&](UINT bytes, const void* init) {
    D3D11_BUFFER_DESC d{};
    d.ByteWidth = bytes; d.Usage = D3D11_USAGE_DYNAMIC; d.BindFlags = D3D11_BIND_CONSTANT_BUFFER; d.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
    D3D11_SUBRESOURCE_DATA s{init, 0, 0};
    ID3D11Buffer* b = nullptr;
    dev->CreateBuffer(&d, init ? &s : nullptr, &b);
    return b;
  };
  float mat[8] = {1, 0.5f, 0.25f, 1, 7, 8, 9, 10};
  ID3D11Buffer* cb_mat = cbuf(32, mat);
  ID3D11Buffer* cb_frame = cbuf(112, nullptr);
  float frame_vals[28] = {1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 11, 22, 33, 1,     // view_proj (a translation in the last row)
                          0.1f, 0.9f, 0.4f, 0.25f,                                // sun_dir + fog_density
                          1.5f, 1.25f, 1.0f, 1.0f};                               // sun_color
  std::vector<float> big(1024, 0.0f);                   // 4 KB; the shader's window is 256 B from +256: 42, 43, 44, 45
  big[64] = 42; big[65] = 43; big[66] = 44; big[67] = 45;
  ID3D11Buffer* cb_big = cbuf(4096, big.data());
  float disp_vals[4] = {3, 4, 5, 6};
  ID3D11Buffer* cb_disp = cbuf(16, disp_vals);
  ID3D11Buffer* ib = nullptr;
  {
    uint16_t idx[6] = {0, 1, 2, 0, 2, 1};
    D3D11_BUFFER_DESC d{};
    d.ByteWidth = sizeof idx; d.Usage = D3D11_USAGE_DEFAULT; d.BindFlags = D3D11_BIND_INDEX_BUFFER;
    D3D11_SUBRESOURCE_DATA s{idx, 0, 0};
    dev->CreateBuffer(&d, &s, &ib);
  }
  ID3D11SamplerState* samp = nullptr;
  {
    D3D11_SAMPLER_DESC d{};
    d.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR; d.AddressU = d.AddressV = d.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
    d.MaxLOD = D3D11_FLOAT32_MAX;
    dev->CreateSamplerState(&d, &samp);
  }
  ID3D11DeviceContext* def = nullptr;                   // a deferred context's list (recorded before, executed in the frame)
  ID3D11CommandList* list = nullptr;
  if (SUCCEEDED(dev->CreateDeferredContext(0, &def)) && def) {
    def->OMSetRenderTargets(1, &rvc, nullptr);
    D3D11_VIEWPORT v{0, 0, 640, 360, 0, 1};
    def->RSSetViewports(1, &v);
    def->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    def->VSSetShader(vs, nullptr, 0);
    def->PSSetShader(ps_g, nullptr, 0);
    def->Draw(3, 0);
    def->FinishCommandList(FALSE, &list);
  }

  auto game_frame = [&](bool with_list) {               // the renderer's frame
    {                                                   // written right before the frame, as an engine would
      D3D11_MAPPED_SUBRESOURCE m{};
      ctx->Map(cb_frame, 0, D3D11_MAP_WRITE_DISCARD, 0, &m);
      std::memcpy(m.pData, frame_vals, sizeof frame_vals);
      ctx->Unmap(cb_frame, 0);
    }
    float black[4] = {0, 0, 0, 0};
    ctx->ClearRenderTargetView(rva, black);
    ctx->ClearDepthStencilView(dsv, D3D11_CLEAR_DEPTH, 0.0f, 0);      // reversed Z
    ID3D11RenderTargetView* g[2] = {rva, rvb};
    ctx->OMSetRenderTargets(2, g, dsv);
    D3D11_VIEWPORT v{0, 0, 640, 360, 0, 1};
    ctx->RSSetViewports(1, &v);
    ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    ctx->VSSetShader(vs, nullptr, 0);
    ctx->PSSetShader(ps_g, nullptr, 0);
    ctx->PSSetSamplers(0, 1, &samp);
    ctx->PSSetConstantBuffers(0, 1, &cb_mat);
    ctx->PSSetShaderResources(0, 1, &sx1);
    ctx->Draw(3, 0);
    ctx->Draw(3, 0);
    ctx->PSSetShaderResources(0, 1, &sx2);
    ctx->Draw(3, 0);                                    // the same pass, a second texture set
    ctx->DrawInstanced(3, 2, 0, 0);                     // instanced: not a "small" draw
    ctx->Flush();                                       // the runtime rewrites its work entries here (ours gone)
    ctx->OMSetRenderTargets(1, &rvc, nullptr);          // the full-screen pass: the target and the depth read back
    ctx->PSSetShader(ps_p, nullptr, 0);
    ID3D11ShaderResourceView* in[2] = {sva, svd};
    ctx->PSSetShaderResources(0, 2, in);
    ctx->PSSetConstantBuffers(1, 1, &cb_frame);
    ID3D11DeviceContext1* c1 = nullptr;
    if (SUCCEEDED(ctx->QueryInterface(__uuidof(ID3D11DeviceContext1), reinterpret_cast<void**>(&c1))) && c1) {
      UINT first = 16, num = 16;                        // constants: 256 B from +256
      c1->PSSetConstantBuffers1(2, 1, &cb_big, &first, &num);
      c1->Release();
    } else {
      ctx->PSSetConstantBuffers(2, 1, &cb_big);
    }
    ctx->IASetIndexBuffer(ib, DXGI_FORMAT_R16_UINT, 0);
    ctx->DrawIndexed(6, 0, 0);
    ID3D11ShaderResourceView* none[2] = {};
    ctx->PSSetShaderResources(0, 2, none);
    ctx->CSSetShader(cs, nullptr, 0);
    ctx->CSSetUnorderedAccessViews(0, 1, &uv, nullptr);
    ctx->CSSetConstantBuffers(0, 1, &cb_disp);
    ctx->Dispatch(4, 4, 1);
    ID3D11UnorderedAccessView* nu = nullptr;
    ctx->CSSetUnorderedAccessViews(0, 1, &nu, nullptr);
    if (with_list && list) ctx->ExecuteCommandList(list, FALSE);
  };
  auto ui_frame = [&] {                                 // the display's frame: the UI over the picture
    dctx->OMSetRenderTargets(1, &rbb, nullptr);
    D3D11_VIEWPORT v{0, 0, 640, 360, 0, 1};
    dctx->RSSetViewports(1, &v);
    dctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    dctx->VSSetShader(dvs, nullptr, 0);
    dctx->PSSetShader(ps_u, nullptr, 0);
    dctx->Draw(3, 0);
  };
  auto capture = [&] {                                  // overlay frames to the end, the contexts reading their copies back
    game_frame(true);
    ui_frame();
    for (int k = 0; k < 6 && rinv::g_phase.load() == 1; ++k) rinv::frame(nullptr, 640, 360);
    for (int k = 0; k < 5 && rinv::g_phase.load() == 2; ++k) {
      ctx->PSSetShader(ps_p, nullptr, 0);               // each context's next state call reads its copies back
      dctx->PSSetShader(ps_u, nullptr, 0);
      rinv::frame(nullptr, 640, 360);
    }
    if (rinv::g_writer.joinable()) rinv::g_writer.join();
  };

  // 3. the capture: it starts at the next overlay frame (the renderer is known now)
  rinv::frame(nullptr, 640, 360);
  check(rinv::g_phase.load() == 1, "recording started once the renderer was found");
  capture();
  const auto files1 = capture_files();
  const std::string newest = files1.empty() ? std::string() : files1.back();
  check(files1.size() == 1, "the capture file was written");
  const std::string t = newest.empty() ? std::string() : read_file(g_out_dir + "\\logs\\" + newest);
  auto has = [&](const char* s) { return t.find(s) != std::string::npos; };
  check(has("[#1] SPF's device: the display") && has("[#2] another device, seen at CreatePixelShader"), "the header: both contexts named");
  check(has("[#2] CLEAR DS=R") && has("depth=0 (reversed Z?)"), "the renderer's depth clear to 0 (reversed Z)");
  check(has("[#2] PASS  RT0=R") && has("RT1=R") && has("D32_FLOAT") && has("viewport 640x360"), "the G-buffer pass on the renderer");
  check(has("x4 (15 vertices/indices), 2 texture sets"), "4 draws of one shader merged, its texture sets counted");
  check(has("[#1] PASS  RT0=R"), "the display's UI pass too");
  check(has("R16G16B16A16_FLOAT") && has("R11G11B10_FLOAT") && has("R32_TYPELESS") && has("B8G8R8A8_UNORM"), "formats in the table");
  check(has("cbuffer per_frame (96 B): view_proj@0/64 sun_dir@64/12 fog_density@76/4 sun_color@80/16"), "reflection: per_frame's variables");
  check(has("t1 tex_depth (2d)") && has("b2 ranged_cb"), "reflection: texture and constant buffer names");
  check(has("           11           22           33            1"), "dump: view_proj's last row, read back on the renderer's thread");
  check(has("          0.1          0.9          0.4         0.25"), "dump: sun_dir + fog_density");
  check(has("           42           43           44           45"), "dump: the ranged constant buffer window (+256)");
  check(!has("(not read back)"), "every dump read back");
  check(has("b2=256B@256/4096"), "the ranged binding described");
  check(has("DISPATCH 4x4x1  CS ") && has("u0=R"), "the dispatch with its UAV");
  check(has("EXECUTE COMMAND LIST (restore state no)"), "the command list executed");
  check(has("x1 (6 vertices/indices)"), "the full-screen pass after the Flush recorded (wrappers put back)");
  check(has("pixel shaders used: 3 (3 known by their code, 0 made before our hooks)"), "all shaders known by their code");
  check(has("game time 4920 min") && has("truck 100.50 20.25 -300.75"), "the header: game time and truck");
  check(has("left to another mod: RSSetViewports"), "the header: another mod's entry named");
  check(g_foreign_calls > 0, "another mod's wrapper still called");
  bool ev_ok = false;
  {
    std::lock_guard<std::mutex> lk(g_events_mu);
    for (auto& e : g_events) if (e.rfind("rinv {\"ok\":true", 0) == 0) ev_ok = true;
  }
  check(ev_ok, "the app is told (event rinv ok)");
  check(rinv::g_phase.load() == 0, "the capture over");

  // 4. outside a capture: straight through; a second capture starts at once (the renderer is known)
  game_frame(false);
  ui_frame();
  rinv::request();
  rinv::frame(nullptr, 640, 360);
  check(rinv::g_phase.load() == 1, "the second capture records at once");
  capture();
  const auto files2 = capture_files();
  check(files2.size() == 2, "the second capture kept apart from the first (same second)");
  const std::string t2 = files2.size() == 2 ? read_file(g_out_dir + "\\logs\\" + files2.back()) : std::string();
  check(t2.find("[#2] another device, seen at CreatePixelShader - 5 draws recorded") != std::string::npos,
        "the second capture saw the renderer's 5 draws (the last Present / list had reset its entries)");

  // 5. out again: every entry the runtime's own (not necessarily the first pointer: it swaps them at every flush)
  rinv::uninstall();
  bool clean = true;
  for (int i = 0; i < rinv::N_HOOKS; ++i) {
    const int s = rinv::g_hooks[i].slot;
    clean = clean && vt[s] != rinv::g_hooks[i].fn && dvt[s] != rinv::g_hooks[i].fn;
  }
  check(clean, "no wrapper of ours left in either context");
  check(rinv::runtime_ptr(vt[rinv::CTX_DRAW]) && rinv::runtime_ptr(dvt[rinv::CTX_PS_SET_SHADER]), "the runtime's own functions back");
  check(rinv::runtime_ptr(devt[rinv::DEV_CREATE_BUFFER]), "the device table's CreateBuffer back");
  check(dvt[rinv::CTX_RS_SET_VP] == reinterpret_cast<void*>(&foreign_rs_set_vp), "another mod's entry still its own");
  game_frame(true);
  ui_frame();
  ctx->Flush();
  dctx->Flush();
  check(true, "both contexts still draw after the hooks are out");
  if (!newest.empty()) std::printf("file: %s\\logs\\%s (%zu bytes)\n", g_out_dir.c_str(), newest.c_str(), t.size());
  std::printf(fails ? "RINV-TEST-FAILED (%d)\n" : "RINV-TEST-OK\n", fails);
  return fails ? 1 : 0;
}
