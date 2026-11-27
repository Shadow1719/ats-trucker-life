// 0.8.77 research: which ID3D11DeviceContext calls make the D3D11 runtime rewrite entries of the immediate context's
// vtable (the render inventory's Draw / Clear wrappers were found reverted after a frame, on WARP, Windows 11).
// For each call: every slot is replaced by a marker copy of its own pointer (same function, a different address
// through a trampoline would be needed... so we only compare: the slot's value before vs after the call).
// Build: cl /std:c++20 /EHsc vtable_reset_probe.cpp d3d11.lib   Run: vtable_reset_probe.exe [warp|hw]
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d11.h>
#include <d3d11_1.h>
#include <cstdio>
#include <cstring>
#include <functional>
#include <string>
#include <vector>

namespace {
constexpr int SLOTS = 145;                  // ID3D11DeviceContext1 has up to ~144 entries
using DrawFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT);
DrawFn o_draw = nullptr;
long hits = 0;
void STDMETHODCALLTYPE my_draw(ID3D11DeviceContext* c, UINT a, UINT b) { ++hits; o_draw(c, a, b); }

void set(void** vt, int slot, void* v) {
  DWORD old = 0;
  VirtualProtect(&vt[slot], sizeof(void*), PAGE_EXECUTE_READWRITE, &old);
  vt[slot] = v;
  VirtualProtect(&vt[slot], sizeof(void*), old, &old);
}
}  // namespace

int main(int argc, char** argv) {
  const bool hw = argc > 1 && std::strcmp(argv[1], "hw") == 0;
  ID3D11Device* dev = nullptr;
  ID3D11DeviceContext* ctx = nullptr;
  D3D_FEATURE_LEVEL fl[] = {D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0};
  HRESULT hr = D3D11CreateDevice(nullptr, hw ? D3D_DRIVER_TYPE_HARDWARE : D3D_DRIVER_TYPE_WARP, nullptr, 0, fl, 2,
                                 D3D11_SDK_VERSION, &dev, nullptr, &ctx);
  if (FAILED(hr)) { std::printf("no device (%s)\n", hw ? "hw" : "warp"); return 2; }
  void** vt = *reinterpret_cast<void***>(ctx);
  MEMORY_BASIC_INFORMATION mbi{};
  VirtualQuery(vt, &mbi, sizeof mbi);
  HMODULE owner = nullptr;
  GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                     reinterpret_cast<LPCSTR>(vt), &owner);
  char mod[MAX_PATH] = "(heap, no module)";
  if (owner) GetModuleFileNameA(owner, mod, MAX_PATH);
  std::printf("device: %s; immediate context vtable %p in %s (protect 0x%lx, type 0x%lx)\n", hw ? "hardware" : "WARP", (void*)vt,
              mod, mbi.Protect, mbi.Type);

  // resources for the calls
  D3D11_TEXTURE2D_DESC td{};
  td.Width = 64; td.Height = 64; td.MipLevels = 1; td.ArraySize = 1; td.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
  td.SampleDesc.Count = 1; td.Usage = D3D11_USAGE_DEFAULT; td.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
  ID3D11Texture2D* t = nullptr;
  dev->CreateTexture2D(&td, nullptr, &t);
  ID3D11RenderTargetView* rtv = nullptr;
  dev->CreateRenderTargetView(t, nullptr, &rtv);
  D3D11_BUFFER_DESC bd{};
  bd.ByteWidth = 256; bd.Usage = D3D11_USAGE_DYNAMIC; bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER; bd.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
  ID3D11Buffer* cb = nullptr;
  dev->CreateBuffer(&bd, nullptr, &cb);
  ID3D11DeviceContext* def = nullptr;
  ID3D11CommandList* list = nullptr;
  dev->CreateDeferredContext(0, &def);
  def->OMSetRenderTargets(1, &rtv, nullptr);
  def->FinishCommandList(FALSE, &list);
  ID3D11CommandList* list2 = nullptr;
  def->OMSetRenderTargets(1, &rtv, nullptr);
  def->FinishCommandList(FALSE, &list2);

  auto owner_of = [](void* p) {
    HMODULE m = nullptr;
    char name[MAX_PATH] = "(no module)";
    if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                           reinterpret_cast<LPCSTR>(p), &m) && m) {
      GetModuleFileNameA(m, name, MAX_PATH);
      const char* s = std::strrchr(name, '\\');
      return std::string(s ? s + 1 : name);
    }
    return std::string(name);
  };
  std::printf("slot owners now: 8 %s, 9 %s, 13 %s, 14 %s, 33 %s, 44 %s, 50 %s, 58 %s, 111 %s\n", owner_of(vt[8]).c_str(),
              owner_of(vt[9]).c_str(), owner_of(vt[13]).c_str(), owner_of(vt[14]).c_str(), owner_of(vt[33]).c_str(),
              owner_of(vt[44]).c_str(), owner_of(vt[50]).c_str(), owner_of(vt[58]).c_str(), owner_of(vt[111]).c_str());
  ctx->Flush();
  std::printf("after a Flush:   8 %s, 9 %s, 13 %s, 14 %s, 33 %s, 44 %s, 50 %s, 58 %s, 111 %s\n", owner_of(vt[8]).c_str(),
              owner_of(vt[9]).c_str(), owner_of(vt[13]).c_str(), owner_of(vt[14]).c_str(), owner_of(vt[33]).c_str(),
              owner_of(vt[44]).c_str(), owner_of(vt[50]).c_str(), owner_of(vt[58]).c_str(), owner_of(vt[111]).c_str());
  ctx->Draw(3, 0);
  std::printf("after a Draw:    13 %s, 50 %s\n", owner_of(vt[13]).c_str(), owner_of(vt[50]).c_str());

  struct Case { const char* name; std::function<void()> run; };
  float black[4] = {0, 0, 0, 0};
  D3D11_TEXTURE2D_DESC ud = td;
  ud.Format = DXGI_FORMAT_R32G32B32A32_FLOAT; ud.BindFlags = D3D11_BIND_UNORDERED_ACCESS | D3D11_BIND_SHADER_RESOURCE;
  ID3D11Texture2D* ut = nullptr;
  dev->CreateTexture2D(&ud, nullptr, &ut);
  ID3D11UnorderedAccessView* uav = nullptr;
  dev->CreateUnorderedAccessView(ut, nullptr, &uav);
  ID3D11ShaderResourceView* srv = nullptr;
  dev->CreateShaderResourceView(t, nullptr, &srv);
  ID3D11UnorderedAccessView* no_uav = nullptr;
  ID3D11ShaderResourceView* no_srv = nullptr;
  std::vector<Case> cases = {
      {"CSSetUnorderedAccessViews", [&] { ctx->CSSetUnorderedAccessViews(0, 1, &uav, nullptr); }},
      {"CSSetUnorderedAccessViews(null)", [&] { ctx->CSSetUnorderedAccessViews(0, 1, &no_uav, nullptr); }},
      {"CSSetShader(null)", [&] { ctx->CSSetShader(nullptr, nullptr, 0); }},
      {"CSSetConstantBuffers", [&] { ctx->CSSetConstantBuffers(0, 1, &cb); }},
      {"CSSetShaderResources", [&] { ctx->CSSetShaderResources(0, 1, &srv); }},
      {"PSSetShaderResources", [&] { ctx->PSSetShaderResources(0, 1, &srv); }},
      {"PSSetShaderResources(null)", [&] { ctx->PSSetShaderResources(0, 1, &no_srv); }},
      {"OMSetRT+UAV", [&] { ctx->OMSetRenderTargetsAndUnorderedAccessViews(1, &rtv, nullptr, 1, 1, &uav, nullptr); }},
      {"OMSetRenderTargets", [&] { ctx->OMSetRenderTargets(1, &rtv, nullptr); }},
      {"VSSetShader(null)", [&] { ctx->VSSetShader(nullptr, nullptr, 0); }},
      {"PSSetShader(null)", [&] { ctx->PSSetShader(nullptr, nullptr, 0); }},
      {"IASetPrimitiveTopology", [&] { ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST); }},
      {"RSSetViewports", [&] { D3D11_VIEWPORT v{0, 0, 64, 64, 0, 1}; ctx->RSSetViewports(1, &v); }},
      {"SetPredication(null)", [&] { ctx->SetPredication(nullptr, FALSE); }},
      {"ClearRenderTargetView", [&] { ctx->ClearRenderTargetView(rtv, black); }},
      {"PSSetConstantBuffers", [&] { ctx->PSSetConstantBuffers(0, 1, &cb); }},
      {"Map/Unmap DISCARD", [&] { D3D11_MAPPED_SUBRESOURCE m{}; ctx->Map(cb, 0, D3D11_MAP_WRITE_DISCARD, 0, &m); ctx->Unmap(cb, 0); }},
      {"Draw(3)", [&] { ctx->Draw(3, 0); }},
      {"Flush", [&] { ctx->Flush(); }},
      {"ClearState", [&] { ctx->ClearState(); }},
      {"ExecuteCommandList(TRUE)", [&] { ctx->ExecuteCommandList(list, TRUE); }},
      {"ExecuteCommandList(FALSE)", [&] { ctx->ExecuteCommandList(list2, FALSE); }},
  };
  for (auto& c : cases) {
    // every slot replaced by a unique marker? Not callable. Instead: Draw (13) patched to ours, then the call, then all
    // slots compared with a snapshot taken right before the call.
    o_draw = reinterpret_cast<DrawFn>(vt[13]) == reinterpret_cast<DrawFn>(&my_draw) ? o_draw : reinterpret_cast<DrawFn>(vt[13]);
    set(vt, 13, reinterpret_cast<void*>(&my_draw));
    void* before[SLOTS];
    std::memcpy(before, vt, sizeof before);
    c.run();
    std::string changed;
    for (int i = 0; i < SLOTS; ++i)
      if (vt[i] != before[i]) changed += " " + std::to_string(i);
    std::printf("%-28s changed slots:%s%s\n", c.name, changed.empty() ? " none" : changed.c_str(),
                vt[13] == reinterpret_cast<void*>(&my_draw) ? "" : "   <- our Draw wrapper GONE");
  }
  // does the vtable ever change while the slots look stable? draw a few times in a row with state changes
  set(vt, 13, reinterpret_cast<void*>(&my_draw));
  hits = 0;
  for (int k = 0; k < 5; ++k) { ctx->OMSetRenderTargets(1, &rtv, nullptr); ctx->Draw(3, 0); }
  std::printf("5 draws after re-patching: %ld reached our wrapper\n", hits);
  // many draws without a flush: does the runtime flush (and rewrite) by itself when its batch fills?
  set(vt, 13, reinterpret_cast<void*>(&my_draw));
  hits = 0;
  int lost_at = -1;
  for (int k = 0; k < 200000; ++k) {
    ctx->Draw(3, 0);
    if (vt[13] != reinterpret_cast<void*>(&my_draw)) { lost_at = k; break; }
  }
  std::printf("200000 draws in a row: %s\n", lost_at < 0 ? "the wrapper stayed" : ("lost after draw " + std::to_string(lost_at)).c_str());

  // Present: the end of every game frame
  WNDCLASSA wc{};
  wc.lpfnWndProc = DefWindowProcA; wc.hInstance = GetModuleHandleA(nullptr); wc.lpszClassName = "vtprobe";
  RegisterClassA(&wc);
  HWND wnd = CreateWindowA("vtprobe", "vtprobe", WS_OVERLAPPEDWINDOW, 0, 0, 320, 240, nullptr, nullptr, wc.hInstance, nullptr);
  DXGI_SWAP_CHAIN_DESC sd{};
  sd.BufferCount = 2; sd.BufferDesc.Width = 320; sd.BufferDesc.Height = 240; sd.BufferDesc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
  sd.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT; sd.OutputWindow = wnd; sd.SampleDesc.Count = 1; sd.Windowed = TRUE;
  sd.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
  IDXGISwapChain* sc = nullptr;
  ID3D11Device* dev2 = nullptr;
  ID3D11DeviceContext* ctx2 = nullptr;
  if (SUCCEEDED(D3D11CreateDeviceAndSwapChain(nullptr, hw ? D3D_DRIVER_TYPE_HARDWARE : D3D_DRIVER_TYPE_WARP, nullptr, 0, fl, 2,
                                              D3D11_SDK_VERSION, &sd, &sc, &dev2, nullptr, &ctx2))) {
    void** vt2 = *reinterpret_cast<void***>(ctx2);
    ID3D11Texture2D* bb = nullptr;
    sc->GetBuffer(0, __uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&bb));
    ID3D11RenderTargetView* brt = nullptr;
    dev2->CreateRenderTargetView(bb, nullptr, &brt);
    ctx2->OMSetRenderTargets(1, &brt, nullptr);
    ctx2->ClearRenderTargetView(brt, black);
    o_draw = reinterpret_cast<DrawFn>(vt2[13]);
    set(vt2, 13, reinterpret_cast<void*>(&my_draw));
    void* before[SLOTS];
    std::memcpy(before, vt2, sizeof before);
    sc->Present(0, 0);
    std::string changed;
    for (int i = 0; i < SLOTS; ++i)
      if (vt2[i] != before[i]) changed += " " + std::to_string(i);
    std::printf("%-28s changed slots:%s%s\n", "Present", changed.empty() ? " none" : changed.c_str(),
                vt2[13] == reinterpret_cast<void*>(&my_draw) ? "" : "   <- our Draw wrapper GONE");
    std::printf("two contexts share one table: %s\n", vt2 == vt ? "yes" : "no (one table per context)");
  } else {
    std::printf("no swap chain here\n");
  }
  ID3D11DeviceContext* def2 = nullptr;
  dev->CreateDeferredContext(0, &def2);
  std::printf("a deferred context's table is the immediate one's: %s\n",
              *reinterpret_cast<void***>(def2) == vt ? "yes (our wrappers see its calls)" : "no");
  return 0;
}
