// 0.8.77 research, part 2: a realistic call sequence with real shaders / states, the immediate context's table diffed
// after every call - which calls make the D3D11 runtime rewrite which entries (part 1, vtable_reset_probe.cpp, used
// null shaders and found only Flush / ExecuteCommandList / Present).
// Build: cl /std:c++20 /EHsc vtable_reset_seq.cpp d3d11.lib d3dcompiler.lib   Run: vtable_reset_seq.exe [warp|hw]
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d11.h>
#include <d3dcompiler.h>
#include <cstdio>
#include <cstring>
#include <functional>
#include <string>
#include <vector>

namespace {
const char* HLSL = R"(
struct VsIn { float3 pos : POSITION; };
float4 vs_main(VsIn i) : SV_Position { return float4(i.pos, 1); }
Texture2D tex0 : register(t0);
SamplerState s0 : register(s0);
cbuffer cb0 : register(b0) { float4 tint; };
float4 ps_main(float4 p : SV_Position) : SV_Target { return tex0.Sample(s0, p.xy) * tint; }
RWTexture2D<float4> u0 : register(u0);
[numthreads(8, 8, 1)] void cs_main(uint3 id : SV_DispatchThreadID) { u0[id.xy] = tint; }
)";
ID3DBlob* compile(const char* entry, const char* target) {
  ID3DBlob *code = nullptr, *err = nullptr;
  if (FAILED(D3DCompile(HLSL, std::strlen(HLSL), nullptr, nullptr, nullptr, entry, target, 0, 0, &code, &err)))
    std::printf("compile %s failed: %s\n", entry, err ? (const char*)err->GetBufferPointer() : "?");
  if (err) err->Release();
  return code;
}
}  // namespace

int main(int argc, char** argv) {
  const bool hw = argc > 1 && std::strcmp(argv[1], "hw") == 0;
  ID3D11Device* dev = nullptr;
  ID3D11DeviceContext* ctx = nullptr;
  D3D_FEATURE_LEVEL fl[] = {D3D_FEATURE_LEVEL_11_0};
  if (FAILED(D3D11CreateDevice(nullptr, hw ? D3D_DRIVER_TYPE_HARDWARE : D3D_DRIVER_TYPE_WARP, nullptr, 0, fl, 1,
                               D3D11_SDK_VERSION, &dev, nullptr, &ctx))) { std::printf("no device\n"); return 2; }
  void** vt = *reinterpret_cast<void***>(ctx);
  ID3DBlob* vb_ = compile("vs_main", "vs_5_0");
  ID3DBlob* pb_ = compile("ps_main", "ps_5_0");
  ID3DBlob* cb_ = compile("cs_main", "cs_5_0");
  ID3D11VertexShader* vs = nullptr;
  ID3D11PixelShader* ps = nullptr;
  ID3D11ComputeShader* cs = nullptr;
  dev->CreateVertexShader(vb_->GetBufferPointer(), vb_->GetBufferSize(), nullptr, &vs);
  dev->CreatePixelShader(pb_->GetBufferPointer(), pb_->GetBufferSize(), nullptr, &ps);
  dev->CreateComputeShader(cb_->GetBufferPointer(), cb_->GetBufferSize(), nullptr, &cs);
  D3D11_INPUT_ELEMENT_DESC ied{"POSITION", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, 0, D3D11_INPUT_PER_VERTEX_DATA, 0};
  ID3D11InputLayout* il = nullptr;
  dev->CreateInputLayout(&ied, 1, vb_->GetBufferPointer(), vb_->GetBufferSize(), &il);
  float verts[9] = {0, 0, 0, 1, 0, 0, 0, 1, 0};
  D3D11_BUFFER_DESC bd{};
  bd.ByteWidth = sizeof verts; bd.Usage = D3D11_USAGE_DEFAULT; bd.BindFlags = D3D11_BIND_VERTEX_BUFFER;
  D3D11_SUBRESOURCE_DATA sd{verts, 0, 0};
  ID3D11Buffer* vb = nullptr;
  dev->CreateBuffer(&bd, &sd, &vb);
  uint16_t idx[3] = {0, 1, 2};
  bd.ByteWidth = sizeof idx; bd.BindFlags = D3D11_BIND_INDEX_BUFFER;
  sd.pSysMem = idx;
  ID3D11Buffer* ib = nullptr;
  dev->CreateBuffer(&bd, &sd, &ib);
  bd.ByteWidth = 16; bd.Usage = D3D11_USAGE_DYNAMIC; bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER; bd.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
  ID3D11Buffer* cbuf = nullptr;
  dev->CreateBuffer(&bd, nullptr, &cbuf);
  D3D11_TEXTURE2D_DESC td{};
  td.Width = 64; td.Height = 64; td.MipLevels = 1; td.ArraySize = 1; td.Format = DXGI_FORMAT_R8G8B8A8_UNORM; td.SampleDesc.Count = 1;
  td.Usage = D3D11_USAGE_DEFAULT; td.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
  ID3D11Texture2D *rt = nullptr, *tx = nullptr, *ut = nullptr, *dt = nullptr;
  dev->CreateTexture2D(&td, nullptr, &rt);
  dev->CreateTexture2D(&td, nullptr, &tx);
  td.Format = DXGI_FORMAT_R32G32B32A32_FLOAT; td.BindFlags = D3D11_BIND_UNORDERED_ACCESS;
  dev->CreateTexture2D(&td, nullptr, &ut);
  td.Format = DXGI_FORMAT_D32_FLOAT; td.BindFlags = D3D11_BIND_DEPTH_STENCIL;
  dev->CreateTexture2D(&td, nullptr, &dt);
  ID3D11RenderTargetView* rtv = nullptr;
  ID3D11ShaderResourceView* srv = nullptr;
  ID3D11UnorderedAccessView* uav = nullptr;
  ID3D11DepthStencilView* dsv = nullptr;
  dev->CreateRenderTargetView(rt, nullptr, &rtv);
  dev->CreateShaderResourceView(tx, nullptr, &srv);
  dev->CreateUnorderedAccessView(ut, nullptr, &uav);
  dev->CreateDepthStencilView(dt, nullptr, &dsv);
  D3D11_SAMPLER_DESC smd{};
  smd.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR; smd.AddressU = smd.AddressV = smd.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
  ID3D11SamplerState* samp = nullptr;
  dev->CreateSamplerState(&smd, &samp);
  D3D11_BLEND_DESC bld{};
  bld.RenderTarget[0].RenderTargetWriteMask = D3D11_COLOR_WRITE_ENABLE_ALL;
  ID3D11BlendState* blend = nullptr;
  dev->CreateBlendState(&bld, &blend);
  D3D11_DEPTH_STENCIL_DESC dsd{};
  dsd.DepthEnable = TRUE; dsd.DepthWriteMask = D3D11_DEPTH_WRITE_MASK_ALL; dsd.DepthFunc = D3D11_COMPARISON_GREATER;
  ID3D11DepthStencilState* dss = nullptr;
  dev->CreateDepthStencilState(&dsd, &dss);
  D3D11_RASTERIZER_DESC rsd{};
  rsd.FillMode = D3D11_FILL_SOLID; rsd.CullMode = D3D11_CULL_NONE; rsd.DepthClipEnable = TRUE;
  ID3D11RasterizerState* rs = nullptr;
  dev->CreateRasterizerState(&rsd, &rs);
  UINT stride = 12, off = 0;
  D3D11_VIEWPORT v{0, 0, 64, 64, 0, 1};
  float black[4] = {0, 0, 0, 0};

  struct Step { const char* name; std::function<void()> run; };
  std::vector<Step> seq = {
      {"ClearRenderTargetView", [&] { ctx->ClearRenderTargetView(rtv, black); }},
      {"ClearDepthStencilView", [&] { ctx->ClearDepthStencilView(dsv, D3D11_CLEAR_DEPTH, 0.f, 0); }},
      {"OMSetRenderTargets", [&] { ctx->OMSetRenderTargets(1, &rtv, dsv); }},
      {"RSSetViewports", [&] { ctx->RSSetViewports(1, &v); }},
      {"RSSetState", [&] { ctx->RSSetState(rs); }},
      {"OMSetBlendState", [&] { ctx->OMSetBlendState(blend, nullptr, 0xffffffff); }},
      {"OMSetDepthStencilState", [&] { ctx->OMSetDepthStencilState(dss, 0); }},
      {"IASetInputLayout", [&] { ctx->IASetInputLayout(il); }},
      {"IASetVertexBuffers", [&] { ctx->IASetVertexBuffers(0, 1, &vb, &stride, &off); }},
      {"IASetIndexBuffer", [&] { ctx->IASetIndexBuffer(ib, DXGI_FORMAT_R16_UINT, 0); }},
      {"IASetPrimitiveTopology", [&] { ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST); }},
      {"VSSetShader", [&] { ctx->VSSetShader(vs, nullptr, 0); }},
      {"PSSetShader", [&] { ctx->PSSetShader(ps, nullptr, 0); }},
      {"PSSetShaderResources", [&] { ctx->PSSetShaderResources(0, 1, &srv); }},
      {"PSSetSamplers", [&] { ctx->PSSetSamplers(0, 1, &samp); }},
      {"Map/Unmap", [&] { D3D11_MAPPED_SUBRESOURCE m{}; ctx->Map(cbuf, 0, D3D11_MAP_WRITE_DISCARD, 0, &m); ctx->Unmap(cbuf, 0); }},
      {"PSSetConstantBuffers", [&] { ctx->PSSetConstantBuffers(0, 1, &cbuf); }},
      {"Draw", [&] { ctx->Draw(3, 0); }},
      {"Draw (again)", [&] { ctx->Draw(3, 0); }},
      {"DrawIndexed", [&] { ctx->DrawIndexed(3, 0, 0); }},
      {"PSSetShader (same)", [&] { ctx->PSSetShader(ps, nullptr, 0); }},
      {"Draw (3rd)", [&] { ctx->Draw(3, 0); }},
      {"CSSetShader", [&] { ctx->CSSetShader(cs, nullptr, 0); }},
      {"CSSetUnorderedAccessViews", [&] { ctx->CSSetUnorderedAccessViews(0, 1, &uav, nullptr); }},
      {"CSSetConstantBuffers", [&] { ctx->CSSetConstantBuffers(0, 1, &cbuf); }},
      {"Dispatch", [&] { ctx->Dispatch(1, 1, 1); }},
      {"Dispatch (again)", [&] { ctx->Dispatch(1, 1, 1); }},
      {"Draw after compute", [&] { ctx->Draw(3, 0); }},
      {"CopyResource", [&] { ctx->CopyResource(tx, rt); }},
      {"Draw after copy", [&] { ctx->Draw(3, 0); }},
  };
  for (int round = 0; round < 2; ++round) {
    std::printf("-- round %d (%s)\n", round + 1, hw ? "hardware" : "WARP");
    for (auto& s : seq) {
      void* before[145];
      std::memcpy(before, vt, sizeof before);
      s.run();
      std::string changed;
      for (int i = 0; i < 145; ++i) if (vt[i] != before[i]) changed += " " + std::to_string(i);
      std::printf("  %-28s%s\n", s.name, changed.empty() ? "" : (" rewrote:" + changed).c_str());
    }
  }
  return 0;
}
