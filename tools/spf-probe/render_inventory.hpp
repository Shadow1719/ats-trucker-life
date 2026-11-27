// 0.8.77 - F0 of the volumetric light plan (docs/research/volumetric_lighting_plan.md): the render inventory.
// the maintainer: "what I like about Snowymoon is that the light is volumetric and real - the default game is awful". Before any
// light of ours goes into the game's frame we have to know that frame. This file only READS; written from scratch.
//
// "RINV capture" (the app: Settings > Debug > Graphics research; or a file logs\rinv_capture.request) records three
// overlay frames of what the game draws and writes them to logs\render_inventory_<time>.txt (the diagnostic zip takes
// the newest four):
//  - the passes in order: the render targets, the depth buffer and the viewport of each; the draws in it per pixel
//    shader (count, indices, how many texture sets), the first draw's textures (t#) and constant buffers (b#);
//  - the clears (a depth cleared to 0 = reversed Z), the compute dispatches, the command lists, where the targets change;
//  - for the small draws (the full-screen passes: sun, fog, tonemap, bloom...) the pixel shader's constant buffers as
//    they were AT that draw (copied on the GPU right there, read back afterwards on that context's own thread): where
//    the camera, the sun and the fog live;
//  - every texture / target with its format and size; every shader with its id and - when the game made it after our
//    hooks went in and its reflection is not stripped - the names of its textures, constant buffers and variables.
// Our plugin loads ~15 s after the game makes its D3D11 devices (game.log 2026-10-26: device at 00:01.9, plugins at
// 00:16.3), so the shaders made before that are known only by their object; the file says how many.
//
// 0.8.78 (the first captures on the sandbox, 2026-10-28, held only the menu's 2D draws): ATS renders the world on one
// D3D11 device and presents through ANOTHER ("Using the DXGI display backend", game.log); SPF - so we - got the display
// one. The device table is d3d11.dll's own, shared by every device in the process (test/two_devices_probe.cpp): our
// wrappers on its creation calls see the renderer's device too, and its immediate context gets the same wrappers. Every
// context has its own table on the heap with its own runtime functions in it (kept per context). A capture waits for
// that second device (20 s at most).
// The D3D11 runtime REWRITES a context table's work entries (Draw*, Dispatch*, Copy*, Clear*) at every Present, Flush
// and ExecuteCommandList (test/vtable_reset_probe.cpp): while a capture records, the entries it never touches put ours
// back - on that context's own thread - and only ever over d3d11.dll's own functions (never over another mod's).
// The hooks go in at the first capture, pass straight through outside it and come out at OnUnload. Nothing of the game
// is changed. Off on a non-D3D11 renderer (it says so).
#ifdef _WIN32
namespace rinv {

using CreateBufFn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*, const D3D11_BUFFER_DESC*, const D3D11_SUBRESOURCE_DATA*, ID3D11Buffer**);
using CreateTexFn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*, const D3D11_TEXTURE2D_DESC*, const D3D11_SUBRESOURCE_DATA*, ID3D11Texture2D**);
using CreatePSFn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*, const void*, SIZE_T, ID3D11ClassLinkage*, ID3D11PixelShader**);
using CreateCSFn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*, const void*, SIZE_T, ID3D11ClassLinkage*, ID3D11ComputeShader**);
using CreateQueryFn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*, const D3D11_QUERY_DESC*, ID3D11Query**);
using RemovedFn = HRESULT(STDMETHODCALLTYPE*)(ID3D11Device*);
using DrawFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT);
using DrawIdxFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT, INT);
using DrawIdxInstFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT, UINT, INT, UINT);
using DrawInstFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT, UINT, UINT);
using IndirectFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, ID3D11Buffer*, UINT);
using DispatchFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT, UINT);
using ClearRtFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, ID3D11RenderTargetView*, const FLOAT*);
using ClearDsFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, ID3D11DepthStencilView*, UINT, FLOAT, UINT8);
using ExecFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, ID3D11CommandList*, BOOL);
using PSSetShaderFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, ID3D11PixelShader*, ID3D11ClassInstance* const*, UINT);
using MapFn = HRESULT(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, ID3D11Resource*, UINT, D3D11_MAP, UINT, D3D11_MAPPED_SUBRESOURCE*);
using OMSetRTFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, ID3D11RenderTargetView* const*, ID3D11DepthStencilView*);
using RSSetVPFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, const D3D11_VIEWPORT*);
using FlushFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*);
using PSSetCBFn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext*, UINT, UINT, ID3D11Buffer* const*);
using PSSetCB1Fn = void(STDMETHODCALLTYPE*)(ID3D11DeviceContext1*, UINT, UINT, ID3D11Buffer* const*, const UINT*, const UINT*);

// the vtable slots (d3d11.h order): ID3D11Device (one table for every device) / ID3D11DeviceContext (one per context)
constexpr int DEV_CREATE_BUFFER = 3, DEV_CREATE_TEX2D = 5, DEV_CREATE_PS = 15, DEV_CREATE_CS = 18, DEV_CREATE_QUERY = 24,
              DEV_REMOVED_REASON = 39;
constexpr int CTX_PS_SET_SHADER = 9, CTX_DRAW_INDEXED = 12, CTX_DRAW = 13, CTX_MAP = 14, CTX_DRAW_INDEXED_INST = 20,
              CTX_DRAW_INST = 21, CTX_OM_SET_RT = 33, CTX_DRAW_INDEXED_INST_IND = 39, CTX_DRAW_INST_IND = 40,
              CTX_DISPATCH = 41, CTX_DISPATCH_IND = 42, CTX_RS_SET_VP = 44, CTX_CLEAR_RT = 50, CTX_CLEAR_DS = 53,
              CTX_EXEC = 58, CTX_FLUSH = 111,
              CTX_PS_SET_CB = 16, CTX1_PS_SET_CB1 = 123;   // 0.8.83: b0 binds, plain and with ranges (ID3D11DeviceContext1)
// our context wrappers: the runtime's work entries first (it rewrites them), then the ones it leaves alone
enum Hook : int {
  H_DRAW_IDX, H_DRAW, H_DRAW_IDX_INST, H_DRAW_INST, H_DRAW_IDX_INST_IND, H_DRAW_INST_IND, H_DISPATCH, H_DISPATCH_IND,
  H_CLEAR_RT, H_CLEAR_DS,
  H_EXEC, H_PS_SET, H_MAP, H_OM_SET, H_RS_VP, H_FLUSH, H_PS_SET_CB, H_PS_SET_CB1,
  N_HOOKS
};
constexpr int FIRST_STABLE = H_EXEC;

constexpr int MAX_CTX = 4;
struct Ctx {                                   // an immediate context we wrap (one per device)
  ID3D11DeviceContext* c = nullptr;            // its device keeps it alive
  ID3D11DeviceContext1* c1 = nullptr;          // constant buffer ranges (one reference)
  ID3D11Device* dev = nullptr;                 // one reference
  void** vt = nullptr;                         // its own table (on the heap)
  std::atomic<void*> orig[N_HOOKS];            // the runtime's functions in THIS table
  bool managed[N_HOOKS] = {};                  // held a d3d11.dll function when we came: ours to wrap
  bool foreign[N_HOOKS] = {};                  // 0.8.86: a stable entry that held ANOTHER mod's forwarder (a mod
                                               // that puts its own table in front of d3d11's): chained after it
  std::string how;                             // how we found it
};
// 0.8.86 (the maintainer's first night with another graphics mod: LIVE light / tonemap "learnt=no", not one [rinv] hook armed):
// such a mod replaces the context's method table with one of its own that forwards every call to d3d11's. Our rule "only over
// d3d11.dll's own functions" then leaves every entry alone. For the STABLE entries (PSSetShader, the constant buffer
// binds, OMSetRenderTargets... - the runtime never rewrites those) a forwarder of another mod is safe to chain after:
// ours goes in front, calls its function, which calls d3d11's. No ring: the other wrapper calls its saved original,
// not the table. TR's own log says of an entry hooked after it: "left to it". The WORK entries (Draw / Dispatch /
// Clear, rewritten by the runtime every frame) keep the strict rule: a capture under TR may miss them, nothing breaks.
inline bool own_ptr(void* p) {
  static uintptr_t lo = 0, hi = 0;
  if (!lo) {
    HMODULE me = nullptr;
    GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                       reinterpret_cast<LPCSTR>(&own_ptr), &me);
    if (me) {
      const auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(me);
      const auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS*>(reinterpret_cast<const uint8_t*>(me) + dos->e_lfanew);
      lo = reinterpret_cast<uintptr_t>(me);
      hi = lo + nt->OptionalHeader.SizeOfImage;
    }
  }
  const auto a = reinterpret_cast<uintptr_t>(p);
  return lo && a >= lo && a < hi;
}
inline bool foreign_forwarder(void* p) {       // not d3d11's, not ours, and real code
  if (!p || own_ptr(p)) return false;
  MEMORY_BASIC_INFORMATION mbi{};
  return VirtualQuery(p, &mbi, sizeof mbi) && (mbi.Protect & (PAGE_EXECUTE | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY));
}
Ctx g_ctx[MAX_CTX];
std::atomic<int> g_nctx{0};                    // published contexts (filled before counted)
std::mutex g_ctx_mu;                           // adding one
void* g_fallback[N_HOOKS] = {};                // a runtime function per entry (a context we do not know: never expected)

CreateBufFn o_create_buf = nullptr;
CreateTexFn o_create_tex = nullptr;
CreatePSFn o_create_ps = nullptr;
CreateCSFn o_create_cs = nullptr;
CreateQueryFn o_create_query = nullptr;
RemovedFn o_removed = nullptr;

std::atomic<long> g_n_ps{0}, g_n_map{0}, g_n_om{0}, g_n_vp{0}, g_n_flush{0};   // state calls while recording
int g_frames_left = 0;                         // overlay frames still to record
int g_readback_frames = 0;                     // overlay frames spent waiting for the read-back
std::atomic<long> g_rearms{0};                 // wrappers put (back) in while recording
std::atomic<uint64_t> g_reverted{0};           // which of them (bit = Hook)

std::atomic<bool> g_want{false};               // "RINV capture" / the request file
std::atomic<int> g_phase{0};                   // 0 idle, 3 waiting for the renderer's device, 1 recording, 2 read-back
std::chrono::steady_clock::time_point g_wait_t0;
bool g_waited_once = false;
int g_wait_seconds = 20;                       // how long a capture waits for the renderer's device
void** g_dvt = nullptr;                        // the device table (d3d11.dll's own)
std::atomic<bool> g_installed{false};
bool g_failed = false;
std::chrono::steady_clock::time_point g_installed_at;
std::atomic<long> g_ps_made{0}, g_cs_made{0};  // shaders the game made since our hooks went in
std::thread g_writer;

// d3d11.dll's image: an entry pointing there is the runtime's own. Ours go only over those - an entry holding someone
// else's code (another mod's wrapper) is left alone, so no two wrappers can ever end up calling each other in a ring.
uintptr_t g_rt_lo = 0, g_rt_hi = 0;
bool runtime_ptr(void* p) {
  const auto a = reinterpret_cast<uintptr_t>(p);
  return a >= g_rt_lo && a < g_rt_hi;
}

inline Ctx* ctx_of(ID3D11DeviceContext* c) {
  const int n = g_nctx.load(std::memory_order_acquire);
  for (int i = 0; i < n; ++i)
    if (g_ctx[i].c == c) return &g_ctx[i];
  return nullptr;
}
inline int ctx_index(const Ctx& x) { return (int)(&x - g_ctx); }
inline void* orig_of(Ctx* x, int i) {
  void* p = x ? x->orig[i].load(std::memory_order_acquire) : nullptr;
  return p ? p : g_fallback[i];
}

// --- shaders made after our hooks: id (the DXBC checksum) + reflection -------------------------------------------------
struct ShaderInfo { std::string id, refl; size_t bytes = 0; };
std::mutex g_sh_mu;
std::unordered_map<void*, ShaderInfo> g_sh;

std::string hex64(const uint8_t* p) {
  char b[17];
  for (int i = 0; i < 8; ++i) std::snprintf(b + 2 * i, 3, "%02x", p[i]);
  return std::string(b, 16);
}

// RDEF: the names the compiler left in the shader (textures, samplers, constant buffers and their variables)
std::string rdef(const uint8_t* r, size_t n) {
  auto u32 = [&](size_t o) -> uint32_t { uint32_t v = 0; if (o + 4 <= n) std::memcpy(&v, r + o, 4); return v; };
  auto str = [&](uint32_t o) -> std::string {
    if (o >= n) return "?";
    size_t e = o;
    while (e < n && r[e] && e - o < 80) ++e;
    return std::string(reinterpret_cast<const char*>(r) + o, e - o);
  };
  const uint32_t ncb = u32(0), cboff = u32(4), nbind = u32(8), bindoff = u32(12);
  const uint8_t major = n > 17 ? r[17] : 0;
  uint32_t var_size = major >= 5 ? 40 : 24, bind_size = 32;
  if (major >= 5 && n >= 56 && u32(28) == 0x31314452u) {          // 'RD11': the sizes of its records
    const uint32_t vs = u32(40), bs = u32(52);
    if (vs == 24 || vs == 40) var_size = vs;
    if (bs == 32 || bs == 40) bind_size = bs;
  }
  static const char* dims[] = {"?", "buf", "1d", "1d[]", "2d", "2d[]", "2dms", "2dms[]", "3d", "cube", "cube[]"};
  std::string out;
  for (uint32_t i = 0; i < nbind && i < 64; ++i) {
    const size_t o = bindoff + (size_t)i * bind_size;
    if (o + 32 > n) break;
    const uint32_t type = u32(o + 4), dim = u32(o + 12), point = u32(o + 20);
    const char reg = type == 0 ? 'b' : type == 3 ? 's' : (type == 4 || type == 6 || type >= 8) ? 'u' : 't';
    out += (out.empty() ? "" : ", ") + std::string(1, reg) + std::to_string(point) + " " + str(u32(o));
    if (reg == 't' || reg == 'u') out += std::string(" (") + (dim <= 10 ? dims[dim] : "?") + ")";
  }
  for (uint32_t i = 0; i < ncb && i < 16; ++i) {
    const size_t o = cboff + (size_t)i * 24;
    if (o + 24 > n) break;
    const uint32_t nvar = u32(o + 4), varoff = u32(o + 8), size = u32(o + 12);
    out += "\n        cbuffer " + str(u32(o)) + " (" + std::to_string(size) + " B):";
    for (uint32_t v = 0; v < nvar && v < 96; ++v) {
      const size_t vo = varoff + (size_t)v * var_size;
      if (vo + 24 > n) break;
      out += " " + str(u32(vo)) + "@" + std::to_string(u32(vo + 4)) + "/" + std::to_string(u32(vo + 8));
    }
    if (out.size() > 6000) { out += " ..."; break; }
  }
  return out.empty() ? std::string("(no names)") : out;
}

std::string reflect(const uint8_t* b, size_t n) {
  if (n < 32 || std::memcmp(b, "DXBC", 4) != 0) return "(not DXBC)";
  uint32_t count = 0;
  std::memcpy(&count, b + 28, 4);
  if (count > 64 || 32 + 4 * (size_t)count > n) return "(bad DXBC)";
  for (uint32_t i = 0; i < count; ++i) {
    uint32_t off = 0, sz = 0;
    std::memcpy(&off, b + 32 + 4 * i, 4);
    if ((size_t)off + 8 > n || std::memcmp(b + off, "RDEF", 4) != 0) continue;
    std::memcpy(&sz, b + off + 4, 4);
    if ((size_t)off + 8 + sz > n) return "(RDEF cut short)";
    return rdef(b + off + 8, sz);
  }
  return "(reflection stripped)";
}

void note_shader(void* obj, const void* bc, SIZE_T n) {
  try {
    const auto* b = static_cast<const uint8_t*>(bc);
    ShaderInfo s;
    s.bytes = n;
    s.id = (n >= 20 && std::memcmp(b, "DXBC", 4) == 0) ? hex64(b + 4) : std::string("nodxbc");
    s.refl = reflect(b, n);
    std::lock_guard<std::mutex> lk(g_sh_mu);
    if (g_sh.size() < 40000) g_sh[obj] = std::move(s);
  } catch (...) {                                     // nothing of ours may ever throw into the game
  }
}

// g_sh_mu held by the caller; it = g_sh.find(p) (or g_sh.end())
std::string shader_name_unlocked(void* p, char kind, std::unordered_map<void*, ShaderInfo>::iterator it) {
  if (!p) return kind == 'P' ? std::string("no PS (depth / stencil only)") : std::string("no CS");
  if (it != g_sh.end()) return std::string(1, kind) + "S " + it->second.id;
  char b[40];
  std::snprintf(b, sizeof b, "%cS ?%06llx", kind, (unsigned long long)(reinterpret_cast<uintptr_t>(p) & 0xffffff));
  return b;
}

std::string shader_name(void* p, char kind) {
  std::lock_guard<std::mutex> lk(g_sh_mu);
  return shader_name_unlocked(p, kind, g_sh.find(p));
}

// --- the device table: creation calls tell us every device of the process ----------------------------------------------
void note_device(ID3D11Device* d, const char* how);   // below

HRESULT STDMETHODCALLTYPE create_buf(ID3D11Device* d, const D3D11_BUFFER_DESC* desc, const D3D11_SUBRESOURCE_DATA* init, ID3D11Buffer** out) {
  note_device(d, "CreateBuffer");
  return o_create_buf(d, desc, init, out);
}
HRESULT STDMETHODCALLTYPE create_tex(ID3D11Device* d, const D3D11_TEXTURE2D_DESC* desc, const D3D11_SUBRESOURCE_DATA* init, ID3D11Texture2D** out) {
  note_device(d, "CreateTexture2D");
  return o_create_tex(d, desc, init, out);
}
HRESULT STDMETHODCALLTYPE create_ps(ID3D11Device* d, const void* bc, SIZE_T n, ID3D11ClassLinkage* cl, ID3D11PixelShader** out) {
  note_device(d, "CreatePixelShader");
  const HRESULT hr = o_create_ps(d, bc, n, cl, out);
  ++g_ps_made;
  if (SUCCEEDED(hr) && out && *out && bc && n >= 32) note_shader(*out, bc, n);
  return hr;
}
HRESULT STDMETHODCALLTYPE create_cs(ID3D11Device* d, const void* bc, SIZE_T n, ID3D11ClassLinkage* cl, ID3D11ComputeShader** out) {
  note_device(d, "CreateComputeShader");
  const HRESULT hr = o_create_cs(d, bc, n, cl, out);
  ++g_cs_made;
  if (SUCCEEDED(hr) && out && *out && bc && n >= 32) note_shader(*out, bc, n);
  return hr;
}
HRESULT STDMETHODCALLTYPE create_query(ID3D11Device* d, const D3D11_QUERY_DESC* desc, ID3D11Query** out) {
  note_device(d, "CreateQuery");
  return o_create_query(d, desc, out);
}
HRESULT STDMETHODCALLTYPE removed_reason(ID3D11Device* d) {
  note_device(d, "GetDeviceRemovedReason");
  return o_removed(d);
}

// --- one capture's record ----------------------------------------------------------------------------------------------
std::string fmt_name(DXGI_FORMAT f) {
  switch ((int)f) {
    case 0: return "UNKNOWN";                 case 2: return "R32G32B32A32_FLOAT";   case 6: return "R32G32B32_FLOAT";
    case 9: return "R16G16B16A16_TYPELESS";   case 10: return "R16G16B16A16_FLOAT";  case 11: return "R16G16B16A16_UNORM";
    case 15: return "R32G32_TYPELESS";        case 16: return "R32G32_FLOAT";        case 19: return "R32G8X24_TYPELESS";
    case 20: return "D32_FLOAT_S8X24_UINT";   case 21: return "R32_FLOAT_X8X24_TYPELESS";
    case 23: return "R10G10B10A2_TYPELESS";   case 24: return "R10G10B10A2_UNORM";   case 26: return "R11G11B10_FLOAT";
    case 27: return "R8G8B8A8_TYPELESS";      case 28: return "R8G8B8A8_UNORM";      case 29: return "R8G8B8A8_UNORM_SRGB";
    case 31: return "R8G8B8A8_SNORM";         case 33: return "R16G16_TYPELESS";     case 34: return "R16G16_FLOAT";
    case 35: return "R16G16_UNORM";           case 37: return "R16G16_SNORM";        case 39: return "R32_TYPELESS";
    case 40: return "D32_FLOAT";              case 41: return "R32_FLOAT";           case 42: return "R32_UINT";
    case 44: return "R24G8_TYPELESS";         case 45: return "D24_UNORM_S8_UINT";   case 46: return "R24_UNORM_X8_TYPELESS";
    case 47: return "X24_TYPELESS_G8_UINT";   case 48: return "R8G8_TYPELESS";       case 49: return "R8G8_UNORM";
    case 51: return "R8G8_SNORM";             case 53: return "R16_TYPELESS";        case 54: return "R16_FLOAT";
    case 55: return "D16_UNORM";              case 56: return "R16_UNORM";           case 57: return "R16_UINT";
    case 60: return "R8_TYPELESS";            case 61: return "R8_UNORM";            case 62: return "R8_UINT";
    case 65: return "A8_UNORM";               case 67: return "R9G9B9E5_SHAREDEXP";
    case 71: return "BC1_UNORM";              case 72: return "BC1_UNORM_SRGB";      case 74: return "BC2_UNORM";
    case 77: return "BC3_UNORM";              case 78: return "BC3_UNORM_SRGB";      case 80: return "BC4_UNORM";
    case 83: return "BC5_UNORM";              case 84: return "BC5_SNORM";           case 87: return "B8G8R8A8_UNORM";
    case 88: return "B8G8R8X8_UNORM";         case 90: return "B8G8R8A8_TYPELESS";   case 91: return "B8G8R8A8_UNORM_SRGB";
    case 93: return "B8G8R8X8_UNORM_SRGB";    case 95: return "BC6H_UF16";           case 96: return "BC6H_SF16";
    case 98: return "BC7_UNORM";              case 99: return "BC7_UNORM_SRGB";
    default: return "format#" + std::to_string((int)f);
  }
}

std::string bind_names(UINT b) {
  std::string s;
  auto add = [&](UINT bit, const char* n) { if (b & bit) s += (s.empty() ? "" : "|") + std::string(n); };
  add(D3D11_BIND_VERTEX_BUFFER, "VB"); add(D3D11_BIND_INDEX_BUFFER, "IB"); add(D3D11_BIND_CONSTANT_BUFFER, "CB");
  add(D3D11_BIND_SHADER_RESOURCE, "SRV"); add(D3D11_BIND_STREAM_OUTPUT, "SO"); add(D3D11_BIND_RENDER_TARGET, "RT");
  add(D3D11_BIND_DEPTH_STENCIL, "DS"); add(D3D11_BIND_UNORDERED_ACCESS, "UAV");
  return s.empty() ? std::string("-") : s;
}

struct Res { int id = 0; std::string desc; UINT w = 0, h = 0; };
struct PsUse {
  void* ps = nullptr;
  long draws = 0;
  uint64_t elems = 0;
  std::unordered_set<uint64_t> sets;           // distinct texture sets (materials)
  std::string first;                           // the first draw's inputs
  std::vector<int> dumps;
};
struct Entry {                                 // a pass (draws into the same targets), or a clear / dispatch / list
  bool pass = false;
  int ctx = 0;                                 // which of our contexts
  void* rt[8] = {};
  void* ds = nullptr;
  UINT vw = 0, vh = 0;
  std::string head;
  long draws = 0, quads = 0;
  std::vector<PsUse> ps;
};
struct Dump { int id = 0, entry = 0, ctx = 0; void* ps = nullptr; UINT slot = 0, first = 0, bytes = 0;
              ID3D11Buffer* st = nullptr; bool read = false; std::vector<uint8_t> data; };

std::mutex g_rec_mu;                           // the record (the contexts' threads and the overlay's)
std::vector<Entry> g_entries;
std::unordered_map<void*, Res> g_res;
std::vector<Dump> g_dumps;
std::set<void*> g_seen_ps, g_seen_cs;
long g_draws = 0, g_small = 0, g_dispatches = 0, g_clears = 0, g_lists = 0, g_dropped = 0;
long g_ctx_draws[MAX_CTX] = {};
int g_res_next = 1;
std::chrono::steady_clock::time_point g_rec_t0;

int res_id(ID3D11Resource* r) {
  if (!r) return 0;
  auto it = g_res.find(r);
  if (it != g_res.end()) return it->second.id;
  Res x;
  x.id = g_res_next++;
  D3D11_RESOURCE_DIMENSION dim = D3D11_RESOURCE_DIMENSION_UNKNOWN;
  r->GetType(&dim);
  char b[256];
  if (dim == D3D11_RESOURCE_DIMENSION_TEXTURE2D) {
    ID3D11Texture2D* t = nullptr;
    if (SUCCEEDED(r->QueryInterface(__uuidof(ID3D11Texture2D), reinterpret_cast<void**>(&t))) && t) {
      D3D11_TEXTURE2D_DESC d{};
      t->GetDesc(&d);
      t->Release();
      x.w = d.Width; x.h = d.Height;
      std::snprintf(b, sizeof b, "tex2d %ux%u %s mips %u%s%s bind %s%s", d.Width, d.Height, fmt_name(d.Format).c_str(),
                    d.MipLevels, d.ArraySize > 1 ? (" array " + std::to_string(d.ArraySize)).c_str() : "",
                    d.SampleDesc.Count > 1 ? (" msaa " + std::to_string(d.SampleDesc.Count)).c_str() : "",
                    bind_names(d.BindFlags).c_str(), d.Usage == D3D11_USAGE_DYNAMIC ? " dynamic" : "");
      x.desc = b;
    }
  } else if (dim == D3D11_RESOURCE_DIMENSION_BUFFER) {
    ID3D11Buffer* t = nullptr;
    if (SUCCEEDED(r->QueryInterface(__uuidof(ID3D11Buffer), reinterpret_cast<void**>(&t))) && t) {
      D3D11_BUFFER_DESC d{};
      t->GetDesc(&d);
      t->Release();
      std::snprintf(b, sizeof b, "buffer %u B bind %s%s", d.ByteWidth, bind_names(d.BindFlags).c_str(),
                    d.StructureByteStride ? (" stride " + std::to_string(d.StructureByteStride)).c_str() : "");
      x.desc = b;
    }
  } else if (dim == D3D11_RESOURCE_DIMENSION_TEXTURE3D) {
    ID3D11Texture3D* t = nullptr;
    if (SUCCEEDED(r->QueryInterface(__uuidof(ID3D11Texture3D), reinterpret_cast<void**>(&t))) && t) {
      D3D11_TEXTURE3D_DESC d{};
      t->GetDesc(&d);
      t->Release();
      std::snprintf(b, sizeof b, "tex3d %ux%ux%u %s mips %u bind %s", d.Width, d.Height, d.Depth, fmt_name(d.Format).c_str(),
                    d.MipLevels, bind_names(d.BindFlags).c_str());
      x.desc = b;
    }
  }
  if (x.desc.empty()) x.desc = "resource type " + std::to_string((int)dim);
  g_res[r] = x;
  return x.id;
}

template <class V> int view_id(V* v) {
  if (!v) return 0;
  ID3D11Resource* r = nullptr;
  v->GetResource(&r);
  const int id = res_id(r);
  if (r) r->Release();
  return id;
}

std::string view_fmt(ID3D11RenderTargetView* v) {
  if (!v) return "";
  D3D11_RENDER_TARGET_VIEW_DESC d{};
  v->GetDesc(&d);
  return fmt_name(d.Format);
}
std::string view_fmt(ID3D11DepthStencilView* v) {
  if (!v) return "";
  D3D11_DEPTH_STENCIL_VIEW_DESC d{};
  v->GetDesc(&d);
  return fmt_name(d.Format) + ((d.Flags & D3D11_DSV_READ_ONLY_DEPTH) ? " read-only" : "");
}

constexpr size_t MAX_ENTRIES = 6000;

Entry& new_entry(const Ctx& x, const std::string& head) {   // callers check MAX_ENTRIES first
  g_entries.emplace_back();
  g_entries.back().head = head;
  g_entries.back().ctx = ctx_index(x);
  return g_entries.back();
}

// the pixel shader's constant buffers at this draw: copied on the GPU right here, read back later on this context's own
// thread (readback below)
void copy_cbuffers(Ctx& x, ID3D11Buffer* const* cb, const UINT* first, const UINT* num, PsUse& a, int entry, void* ps) {
  for (UINT s = 0; s < 8; ++s) {
    if (!cb[s] || g_dumps.size() >= 120) continue;
    D3D11_BUFFER_DESC bd{};
    cb[s]->GetDesc(&bd);
    UINT off = first ? first[s] * 16 : 0;
    UINT bytes = num ? num[s] * 16 : bd.ByteWidth;
    if (off >= bd.ByteWidth) continue;
    bytes = (std::min)(bytes, bd.ByteWidth - off);
    bytes = (std::min)(bytes, 65536u);
    if (!bytes) continue;
    const bool whole = off == 0 && bytes == bd.ByteWidth;
    D3D11_BUFFER_DESC sd{};
    sd.ByteWidth = bytes;
    sd.Usage = D3D11_USAGE_STAGING;
    sd.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    ID3D11Buffer* st = nullptr;
    if (FAILED(x.dev->CreateBuffer(&sd, nullptr, &st)) || !st) continue;   // the staging copy on the buffer's own device
    if (whole) x.c->CopyResource(st, cb[s]);
    else {
      D3D11_BOX box{off, 0, 0, off + bytes, 1, 1};
      x.c->CopySubresourceRegion(st, 0, 0, 0, 0, cb[s], 0, &box);
    }
    Dump d;
    d.id = (int)g_dumps.size() + 1; d.entry = entry; d.ctx = ctx_index(x); d.ps = ps; d.slot = s; d.first = off;
    d.bytes = bytes; d.st = st;
    g_dumps.push_back(std::move(d));
    a.dumps.push_back((int)g_dumps.size());
  }
}

struct Refs {                                    // what the Get calls AddRef'd: released on every way out
  IUnknown* p[48] = {};
  int n = 0;
  void add(IUnknown* u) { if (u && n < 48) p[n++] = u; }
  ~Refs() { for (int i = 0; i < n; ++i) p[i]->Release(); }
};

void rec_draw(Ctx& x, uint64_t elems, bool quad) {
  try {
    std::lock_guard<std::mutex> lk(g_rec_mu);
    if (g_phase.load() != 1) return;
    ID3D11DeviceContext* c = x.c;
    const int me = ctx_index(x);
    ++g_draws;
    ++g_ctx_draws[me];
    if (quad) ++g_small;
    if (g_entries.size() >= MAX_ENTRIES) { ++g_dropped; return; }
    Refs refs;
    ID3D11RenderTargetView* rtv[8] = {};
    ID3D11DepthStencilView* dsv = nullptr;
    c->OMGetRenderTargets(8, rtv, &dsv);
    for (auto* v : rtv) refs.add(v);
    refs.add(dsv);
    D3D11_VIEWPORT vp{};
    UINT nvp = 1;
    c->RSGetViewports(&nvp, &vp);
    ID3D11PixelShader* ps = nullptr;
    UINT nci = 0;
    c->PSGetShader(&ps, nullptr, &nci);
    refs.add(ps);
    ID3D11ShaderResourceView* srv[16] = {};
    c->PSGetShaderResources(0, 16, srv);
    for (auto* v : srv) refs.add(v);
    ID3D11Buffer* cb[8] = {};
    UINT first[8] = {}, num[8] = {};
    const bool ranged = x.c1 != nullptr;
    if (ranged) x.c1->PSGetConstantBuffers1(0, 8, cb, first, num);
    else c->PSGetConstantBuffers(0, 8, cb);
    for (UINT i = 0; i < 8; ++i) {
      if (!cb[i]) continue;
      refs.add(cb[i]);
      if (!ranged) continue;
      D3D11_BUFFER_DESC bd{};
      cb[i]->GetDesc(&bd);
      const UINT all = bd.ByteWidth / 16;          // bound without a range: the whole buffer (the runtime may say 0 / 4096)
      if (num[i] == 0 || first[i] >= all) { first[i] = 0; num[i] = all; }
      else if (first[i] + num[i] > all) num[i] = all - first[i];
    }

    const UINT vw = nvp ? (UINT)vp.Width : 0, vh = nvp ? (UINT)vp.Height : 0;
    Entry* e = g_entries.empty() ? nullptr : &g_entries.back();
    bool same = e && e->pass && e->ctx == me && e->ds == dsv && e->vw == vw && e->vh == vh;
    for (int i = 0; same && i < 8; ++i) same = e->rt[i] == rtv[i];
    if (!same) {
      std::string head;
      for (int i = 0; i < 8; ++i)
        if (rtv[i]) head += "RT" + std::to_string(i) + "=R" + std::to_string(view_id(rtv[i])) + " " + view_fmt(rtv[i]) + "  ";
      if (dsv) head += "DS=R" + std::to_string(view_id(dsv)) + " " + view_fmt(dsv) + "  ";
      if (head.empty()) head = "(no target)  ";
      head += "viewport " + std::to_string(vw) + "x" + std::to_string(vh);
      Entry& n = new_entry(x, head);
      n.pass = true;
      for (int i = 0; i < 8; ++i) n.rt[i] = rtv[i];
      n.ds = dsv; n.vw = vw; n.vh = vh;
      e = &g_entries.back();
    }
    ++e->draws;
    if (quad) ++e->quads;
    PsUse* a = nullptr;
    for (auto& u : e->ps) if (u.ps == ps) { a = &u; break; }
    if (!a && e->ps.size() < 48) {
      e->ps.emplace_back();
      a = &e->ps.back();
      a->ps = ps;
      std::string in;
      for (UINT i = 0; i < 16; ++i)
        if (srv[i]) in += "t" + std::to_string(i) + "=R" + std::to_string(view_id(srv[i])) + " ";
      for (UINT i = 0; i < 8; ++i)
        if (cb[i]) {
          D3D11_BUFFER_DESC bd{};
          cb[i]->GetDesc(&bd);
          in += "b" + std::to_string(i) + "=" + (ranged && (first[i] || num[i] * 16 != bd.ByteWidth)
                    ? std::to_string(num[i] * 16) + "B@" + std::to_string(first[i] * 16) + "/" + std::to_string(bd.ByteWidth)
                    : std::to_string(bd.ByteWidth) + "B") + " ";
        }
      a->first = in.empty() ? std::string("(no textures, no constants)") : in;
    }
    if (a) {
      ++a->draws;
      a->elems += elems;
      if (a->sets.size() < 20000) {
        uint64_t h = 1469598103934665603ull;
        for (auto* v : srv) { h ^= reinterpret_cast<uintptr_t>(v); h *= 1099511628211ull; }
        a->sets.insert(h);
      }
      if (quad && a->dumps.size() < 4)
        copy_cbuffers(x, cb, ranged ? first : nullptr, ranged ? num : nullptr, *a, (int)g_entries.size(), ps);
    }
    if (ps) g_seen_ps.insert(ps);
  } catch (...) {
  }
}

void rec_dispatch(Ctx& x, const std::string& what) {
  try {
    std::lock_guard<std::mutex> lk(g_rec_mu);
    if (g_phase.load() != 1) return;
    ID3D11DeviceContext* c = x.c;
    ++g_dispatches;
    if (g_entries.size() >= MAX_ENTRIES) { ++g_dropped; return; }
    Refs refs;
    ID3D11ComputeShader* cs = nullptr;
    UINT nci = 0;
    c->CSGetShader(&cs, nullptr, &nci);
    refs.add(cs);
    ID3D11ShaderResourceView* srv[16] = {};
    c->CSGetShaderResources(0, 16, srv);
    for (auto* v : srv) refs.add(v);
    ID3D11UnorderedAccessView* uav[8] = {};
    c->CSGetUnorderedAccessViews(0, 8, uav);
    for (auto* v : uav) refs.add(v);
    ID3D11Buffer* cb[8] = {};
    c->CSGetConstantBuffers(0, 8, cb);
    for (auto* b : cb) refs.add(b);
    std::string h = what + "  " + shader_name(cs, 'C') + "  ";
    for (UINT i = 0; i < 16; ++i) if (srv[i]) h += "t" + std::to_string(i) + "=R" + std::to_string(view_id(srv[i])) + " ";
    for (UINT i = 0; i < 8; ++i) if (uav[i]) h += "u" + std::to_string(i) + "=R" + std::to_string(view_id(uav[i])) + " ";
    for (UINT i = 0; i < 8; ++i)
      if (cb[i]) { D3D11_BUFFER_DESC bd{}; cb[i]->GetDesc(&bd); h += "b" + std::to_string(i) + "=" + std::to_string(bd.ByteWidth) + "B "; }
    new_entry(x, h);
    if (cs) g_seen_cs.insert(cs);
  } catch (...) {
  }
}

void rec_note(Ctx& x, const std::function<std::string()>& what, long* counter) {
  try {
    std::lock_guard<std::mutex> lk(g_rec_mu);
    if (g_phase.load() != 1) return;
    ++*counter;
    if (g_entries.size() >= MAX_ENTRIES) { ++g_dropped; return; }
    new_entry(x, what());
  } catch (...) {
  }
}

// --- the context wrappers: straight through unless a capture is on ------------------------------------------------------
inline bool recording() { return g_phase.load(std::memory_order_relaxed) == 1; }
void rearm(Ctx& x);
void readback(Ctx& x);
inline void after_call(Ctx* x) {                 // on that context's own thread
  if (!x) return;
  const int ph = g_phase.load(std::memory_order_relaxed);
  if (ph == 1) rearm(*x);                        // the runtime may have rewritten its work entries in there
  else if (ph == 2) readback(*x);
}
template <class F> inline F orig(Ctx* x, int i) { return reinterpret_cast<F>(orig_of(x, i)); }

void STDMETHODCALLTYPE h_draw(ID3D11DeviceContext* c, UINT vc, UINT sv) {
  Ctx* x = ctx_of(c);
  if (x && recording()) rec_draw(*x, vc, vc <= 6);
  orig<DrawFn>(x, H_DRAW)(c, vc, sv);
  after_call(x);
}
void STDMETHODCALLTYPE h_draw_idx(ID3D11DeviceContext* c, UINT ic, UINT si, INT bv) {
  Ctx* x = ctx_of(c);
  if (x && recording()) rec_draw(*x, ic, ic <= 6);
  orig<DrawIdxFn>(x, H_DRAW_IDX)(c, ic, si, bv);
  after_call(x);
}
void STDMETHODCALLTYPE h_draw_idx_inst(ID3D11DeviceContext* c, UINT ic, UINT n, UINT si, INT bv, UINT sn) {
  Ctx* x = ctx_of(c);
  if (x && recording()) rec_draw(*x, (uint64_t)ic * n, ic <= 6 && n == 1);
  orig<DrawIdxInstFn>(x, H_DRAW_IDX_INST)(c, ic, n, si, bv, sn);
  after_call(x);
}
void STDMETHODCALLTYPE h_draw_inst(ID3D11DeviceContext* c, UINT vc, UINT n, UINT sv, UINT sn) {
  Ctx* x = ctx_of(c);
  if (x && recording()) rec_draw(*x, (uint64_t)vc * n, vc <= 6 && n == 1);
  orig<DrawInstFn>(x, H_DRAW_INST)(c, vc, n, sv, sn);
  after_call(x);
}
void STDMETHODCALLTYPE h_draw_idx_inst_ind(ID3D11DeviceContext* c, ID3D11Buffer* b, UINT off) {
  Ctx* x = ctx_of(c);
  if (x && recording()) rec_draw(*x, 0, false);
  orig<IndirectFn>(x, H_DRAW_IDX_INST_IND)(c, b, off);
  after_call(x);
}
void STDMETHODCALLTYPE h_draw_inst_ind(ID3D11DeviceContext* c, ID3D11Buffer* b, UINT off) {
  Ctx* x = ctx_of(c);
  if (x && recording()) rec_draw(*x, 0, false);
  orig<IndirectFn>(x, H_DRAW_INST_IND)(c, b, off);
  after_call(x);
}
void STDMETHODCALLTYPE h_dispatch(ID3D11DeviceContext* c, UINT gx, UINT gy, UINT gz) {
  Ctx* x = ctx_of(c);
  if (x && recording()) rec_dispatch(*x, "DISPATCH " + std::to_string(gx) + "x" + std::to_string(gy) + "x" + std::to_string(gz));
  orig<DispatchFn>(x, H_DISPATCH)(c, gx, gy, gz);
  after_call(x);
}
void STDMETHODCALLTYPE h_dispatch_ind(ID3D11DeviceContext* c, ID3D11Buffer* b, UINT off) {
  Ctx* x = ctx_of(c);
  if (x && recording()) rec_dispatch(*x, "DISPATCH (indirect)");
  orig<IndirectFn>(x, H_DISPATCH_IND)(c, b, off);
  after_call(x);
}
void STDMETHODCALLTYPE h_clear_rt(ID3D11DeviceContext* c, ID3D11RenderTargetView* v, const FLOAT* col) {
  Ctx* x = ctx_of(c);
  if (x && recording())
    rec_note(*x, [&] {
      char b[96];
      std::snprintf(b, sizeof b, " to (%.3g %.3g %.3g %.3g)", col ? col[0] : 0.f, col ? col[1] : 0.f, col ? col[2] : 0.f, col ? col[3] : 0.f);
      return "CLEAR RT=R" + std::to_string(view_id(v)) + " " + view_fmt(v) + b;
    }, &g_clears);
  orig<ClearRtFn>(x, H_CLEAR_RT)(c, v, col);
  after_call(x);
}
void STDMETHODCALLTYPE h_clear_ds(ID3D11DeviceContext* c, ID3D11DepthStencilView* v, UINT flags, FLOAT depth, UINT8 stencil) {
  Ctx* x = ctx_of(c);
  if (x && recording())
    rec_note(*x, [&] {
      char b[96];
      std::snprintf(b, sizeof b, "%s depth=%g%s stencil=%u%s", (flags & D3D11_CLEAR_DEPTH) ? "" : " (depth kept)", depth,
                    depth == 0.0f && (flags & D3D11_CLEAR_DEPTH) ? " (reversed Z?)" : "", (unsigned)stencil,
                    (flags & D3D11_CLEAR_STENCIL) ? "" : " (stencil kept)");
      return "CLEAR DS=R" + std::to_string(view_id(v)) + " " + view_fmt(v) + b;
    }, &g_clears);
  orig<ClearDsFn>(x, H_CLEAR_DS)(c, v, flags, depth, stencil);
  after_call(x);
}
// the entries the runtime leaves alone, called all through a frame: each one puts the work wrappers back
void STDMETHODCALLTYPE h_exec(ID3D11DeviceContext* c, ID3D11CommandList* l, BOOL restore) {
  Ctx* x = ctx_of(c);
  if (x && recording()) rec_note(*x, [&] { return std::string("EXECUTE COMMAND LIST (restore state ") + (restore ? "yes)" : "no)"); }, &g_lists);
  orig<ExecFn>(x, H_EXEC)(c, l, restore);
  after_call(x);
}
void STDMETHODCALLTYPE h_ps_set_shader(ID3D11DeviceContext* c, ID3D11PixelShader* ps, ID3D11ClassInstance* const* ci, UINT n) {
  Ctx* x = ctx_of(c);
  if (recording()) ++g_n_ps;
  orig<PSSetShaderFn>(x, H_PS_SET)(c, ps, ci, n);
  if (x) post::on_ps(c, ps);                        // 0.8.79: the tonemap's shader learnt / flagged here
  if (x) light::on_ps(c, ps);                       // 0.8.83: the sun's shader - its constants swapped for ours
  if (x) tone::on_ps(c, ps);                        // 0.8.84: the tonemap's shader - its exposure / curve rows swapped
  after_call(x);
}
// 0.8.83: b0 binds. While the sun's shader is bound, the draw gets OUR buffer (the game's bytes x the light dials)
void STDMETHODCALLTYPE h_ps_set_cb(ID3D11DeviceContext* c, UINT start, UINT n, ID3D11Buffer* const* b) {
  Ctx* x = ctx_of(c);
  ID3D11Buffer* tmp[D3D11_COMMONSHADER_CONSTANT_BUFFER_API_SLOT_COUNT];
  ID3D11Buffer* ours = nullptr;
  UINT ours_num = 0;
  if (x && b && n <= D3D11_COMMONSHADER_CONSTANT_BUFFER_API_SLOT_COUNT &&
      (light::on_cb(c, start, n, b, nullptr, nullptr, ours, ours_num) || tone::on_cb(c, start, n, b, nullptr, nullptr, ours, ours_num))) {
    std::memcpy(tmp, b, n * sizeof(ID3D11Buffer*));
    tmp[0] = ours;
    b = tmp;
  }
  orig<PSSetCBFn>(x, H_PS_SET_CB)(c, start, n, b);
  after_call(x);
}
void STDMETHODCALLTYPE h_ps_set_cb1(ID3D11DeviceContext1* c, UINT start, UINT n, ID3D11Buffer* const* b, const UINT* first, const UINT* num) {
  Ctx* x = ctx_of(c);
  ID3D11Buffer* tmp[D3D11_COMMONSHADER_CONSTANT_BUFFER_API_SLOT_COUNT];
  UINT tf[D3D11_COMMONSHADER_CONSTANT_BUFFER_API_SLOT_COUNT], tn[D3D11_COMMONSHADER_CONSTANT_BUFFER_API_SLOT_COUNT];
  ID3D11Buffer* ours = nullptr;
  UINT ours_num = 0;
  if (x && b && n <= D3D11_COMMONSHADER_CONSTANT_BUFFER_API_SLOT_COUNT &&
      (light::on_cb(c, start, n, b, first, num, ours, ours_num) || tone::on_cb(c, start, n, b, first, num, ours, ours_num))) {
    std::memcpy(tmp, b, n * sizeof(ID3D11Buffer*));
    tmp[0] = ours;
    b = tmp;
    if (first && num) {                             // ours is whole: slot 0 from its start, its own constant count
      std::memcpy(tf, first, n * sizeof(UINT)); std::memcpy(tn, num, n * sizeof(UINT));
      tf[0] = 0; tn[0] = ours_num;
      first = tf; num = tn;
    }
  }
  orig<PSSetCB1Fn>(x, H_PS_SET_CB1)(c, start, n, b, first, num);
  after_call(x);
}
HRESULT STDMETHODCALLTYPE h_map(ID3D11DeviceContext* c, ID3D11Resource* r, UINT sub, D3D11_MAP t, UINT f, D3D11_MAPPED_SUBRESOURCE* m) {
  Ctx* x = ctx_of(c);
  if (recording()) ++g_n_map;
  const HRESULT hr = orig<MapFn>(x, H_MAP)(c, r, sub, t, f, m);
  after_call(x);
  return hr;
}
void STDMETHODCALLTYPE h_om_set_rt(ID3D11DeviceContext* c, UINT n, ID3D11RenderTargetView* const* v, ID3D11DepthStencilView* d) {
  Ctx* x = ctx_of(c);
  if (x && recording() && ++g_n_om <= 300) {     // where the targets change, even when no draw follows through us
    long dummy = 0;
    rec_note(*x, [&] {
      std::string t = "OMSetRenderTargets " + std::to_string(n) + ":";
      for (UINT i = 0; v && i < n && i < 8; ++i)
        if (v[i]) t += " R" + std::to_string(view_id(v[i])) + " " + view_fmt(v[i]);
      if (d) t += "  DS R" + std::to_string(view_id(d)) + " " + view_fmt(d);
      return t;
    }, &dummy);
  }
  if (x) post::on_rt(c, n, v);                      // 0.8.79: our pass runs here, right after the tonemap's draw
  if (x) light::on_rt(c, n, v, d);                  // 0.8.83: the sun pass's targets - its shader learnt, its b0 swapped
  if (x) tone::on_rt(c);                            // 0.8.84: the tonemap's target - its b0 swapped if still the game's
  orig<OMSetRTFn>(x, H_OM_SET)(c, n, v, d);
  after_call(x);
}
void STDMETHODCALLTYPE h_rs_set_vp(ID3D11DeviceContext* c, UINT n, const D3D11_VIEWPORT* v) {
  Ctx* x = ctx_of(c);
  if (recording()) ++g_n_vp;
  orig<RSSetVPFn>(x, H_RS_VP)(c, n, v);
  after_call(x);
}
void STDMETHODCALLTYPE h_flush(ID3D11DeviceContext* c) {
  Ctx* x = ctx_of(c);
  if (recording()) ++g_n_flush;
  orig<FlushFn>(x, H_FLUSH)(c);
  after_call(x);
}

struct HookDef { int slot; void* fn; const char* name; };
const HookDef g_hooks[N_HOOKS] = {               // in the order of Hook
    {CTX_DRAW_INDEXED, reinterpret_cast<void*>(&h_draw_idx), "DrawIndexed"},
    {CTX_DRAW, reinterpret_cast<void*>(&h_draw), "Draw"},
    {CTX_DRAW_INDEXED_INST, reinterpret_cast<void*>(&h_draw_idx_inst), "DrawIndexedInstanced"},
    {CTX_DRAW_INST, reinterpret_cast<void*>(&h_draw_inst), "DrawInstanced"},
    {CTX_DRAW_INDEXED_INST_IND, reinterpret_cast<void*>(&h_draw_idx_inst_ind), "DrawIndexedInstancedIndirect"},
    {CTX_DRAW_INST_IND, reinterpret_cast<void*>(&h_draw_inst_ind), "DrawInstancedIndirect"},
    {CTX_DISPATCH, reinterpret_cast<void*>(&h_dispatch), "Dispatch"},
    {CTX_DISPATCH_IND, reinterpret_cast<void*>(&h_dispatch_ind), "DispatchIndirect"},
    {CTX_CLEAR_RT, reinterpret_cast<void*>(&h_clear_rt), "ClearRenderTargetView"},
    {CTX_CLEAR_DS, reinterpret_cast<void*>(&h_clear_ds), "ClearDepthStencilView"},
    {CTX_EXEC, reinterpret_cast<void*>(&h_exec), "ExecuteCommandList"},
    {CTX_PS_SET_SHADER, reinterpret_cast<void*>(&h_ps_set_shader), "PSSetShader"},
    {CTX_MAP, reinterpret_cast<void*>(&h_map), "Map"},
    {CTX_OM_SET_RT, reinterpret_cast<void*>(&h_om_set_rt), "OMSetRenderTargets"},
    {CTX_RS_SET_VP, reinterpret_cast<void*>(&h_rs_set_vp), "RSSetViewports"},
    {CTX_FLUSH, reinterpret_cast<void*>(&h_flush), "Flush"},
    {CTX_PS_SET_CB, reinterpret_cast<void*>(&h_ps_set_cb), "PSSetConstantBuffers"},
    {CTX1_PS_SET_CB1, reinterpret_cast<void*>(&h_ps_set_cb1), "PSSetConstantBuffers1"},
};

bool write_slot(void** vt, int slot, void* v) {
  MEMORY_BASIC_INFORMATION mbi{};
  if (VirtualQuery(&vt[slot], &mbi, sizeof mbi) && !(mbi.Protect & PAGE_GUARD) &&
      (mbi.Protect & (PAGE_READWRITE | PAGE_EXECUTE_READWRITE | PAGE_WRITECOPY | PAGE_EXECUTE_WRITECOPY))) {
    vt[slot] = v;                                  // a context's table on the heap: writable as it is
    return true;
  }
  DWORD old = 0;                                   // the device table (d3d11.dll's image): read-only
  if (!VirtualProtect(&vt[slot], sizeof(void*), PAGE_READWRITE, &old)) return false;
  vt[slot] = v;
  VirtualProtect(&vt[slot], sizeof(void*), old, &old);
  return true;
}

// a context entry: its runtime function becomes "the original" (of this table), ours goes in front of it
bool arm_slot(Ctx& x, int i) {
  const int slot = g_hooks[i].slot;
  void* fn = g_hooks[i].fn;
  if (slot > 114 && !x.c1) return false;           // an ID3D11DeviceContext1 entry: only on a context that has them
  void* cur = x.vt[slot];
  if (cur == fn) return true;
  if (!runtime_ptr(cur) && !(i >= FIRST_STABLE && x.foreign[i] && foreign_forwarder(cur))) return false;
  x.orig[i].store(cur, std::memory_order_release);   // the original is in place before anyone can call us
  return write_slot(x.vt, slot, fn);
}

// the work entries back in (the runtime rewrote them) - only from this context's own thread
void rearm(Ctx& x) {
  for (int i = 0; i < FIRST_STABLE; ++i) {
    if (!x.managed[i] || x.vt[g_hooks[i].slot] == g_hooks[i].fn) continue;
    if (arm_slot(x, i)) {
      ++g_rearms;
      g_reverted.fetch_or(1ull << i);
    }
  }
}

// the constant buffers this context copied during the capture: read back on its own thread (an immediate context is
// not to be used from another), with the runtime's Map of this table (not through our wrapper)
void readback(Ctx& x) {
  static thread_local bool busy = false;
  if (busy) return;
  busy = true;
  try {
    const int me = ctx_index(x);
    std::lock_guard<std::mutex> lk(g_rec_mu);
    if (g_phase.load() == 2) {
      for (auto& d : g_dumps) {
        if (d.ctx != me || d.read) continue;
        if (d.st) {
          D3D11_MAPPED_SUBRESOURCE m{};
          if (SUCCEEDED(orig<MapFn>(&x, H_MAP)(x.c, d.st, 0, D3D11_MAP_READ, 0, &m)) && m.pData) {
            d.data.assign(static_cast<const uint8_t*>(m.pData), static_cast<const uint8_t*>(m.pData) + d.bytes);
            x.c->Unmap(d.st, 0);
          }
          d.st->Release();
          d.st = nullptr;
        }
        d.read = true;
      }
    }
  } catch (...) {
  }
  busy = false;
}

std::string reverted_names() {
  std::string s;
  const uint64_t r = g_reverted.load();
  for (int i = 0; i < N_HOOKS; ++i)
    if (r & (1ull << i)) s += (s.empty() ? "" : " ") + std::string(g_hooks[i].name);
  return s.empty() ? std::string("none") : s;
}

// a device's immediate context into our list (g_ctx_mu held). The entries the runtime never rewrites get our wrappers
// now - from any thread, nothing races us there; the work entries get them later from those, on the context's own thread.
bool add_context(ID3D11Device* d, const std::string& how) {
  const int n = g_nctx.load();
  for (int i = 0; i < n; ++i)
    if (g_ctx[i].dev == d) return true;
  if (n >= MAX_CTX) return false;
  ID3D11DeviceContext* c = nullptr;
  d->GetImmediateContext(&c);
  if (!c) return false;
  Ctx& x = g_ctx[n];
  x.dev = d;
  d->AddRef();
  x.c = c;
  c->Release();                                  // the device keeps its immediate context alive
  if (FAILED(c->QueryInterface(__uuidof(ID3D11DeviceContext1), reinterpret_cast<void**>(&x.c1)))) x.c1 = nullptr;
  x.vt = *reinterpret_cast<void***>(c);
  x.how = how;
  std::string left, chained;
  for (int i = 0; i < N_HOOKS; ++i) {
    void* cur = x.vt[g_hooks[i].slot];
    x.managed[i] = runtime_ptr(cur);
    x.foreign[i] = false;
    if (!x.managed[i] && i >= FIRST_STABLE && foreign_forwarder(cur)) {   // 0.8.86: another mod's table in front
      x.managed[i] = x.foreign[i] = true;
      chained += " " + std::string(g_hooks[i].name);
    }
    x.orig[i].store(x.managed[i] ? cur : nullptr, std::memory_order_relaxed);
    if (x.managed[i] && !x.foreign[i] && !g_fallback[i]) g_fallback[i] = cur;
    if (!x.managed[i]) left += " " + std::string(g_hooks[i].name);
  }
  g_nctx.store(n + 1, std::memory_order_release);   // published: our wrappers find it from here on
  for (int i = FIRST_STABLE; i < N_HOOKS; ++i)
    if (x.managed[i]) arm_slot(x, i);
  log_line("rinv", "context #" + std::to_string(n + 1) + " (" + how + ")" +
                   (chained.empty() ? std::string() : "; chained after another mod's wrapper:" + chained) +
                   (left.empty() ? std::string() : "; left to another mod:" + left));
  return true;
}

void note_device(ID3D11Device* d, const char* how) {
  if (!d || !g_installed.load(std::memory_order_acquire)) return;
  const int n = g_nctx.load(std::memory_order_acquire);
  for (int i = 0; i < n; ++i)
    if (g_ctx[i].dev == d) return;
  if (n >= MAX_CTX) return;
  try {
    std::lock_guard<std::mutex> lk(g_ctx_mu);
    add_context(d, std::string("another device, seen at ") + how);
  } catch (...) {
  }
}

struct DevHook { int slot; void* fn; void** orig; const char* name; bool armed; };
DevHook g_dev_hooks[] = {
    {DEV_CREATE_BUFFER, reinterpret_cast<void*>(&create_buf), reinterpret_cast<void**>(&o_create_buf), "CreateBuffer", false},
    {DEV_CREATE_TEX2D, reinterpret_cast<void*>(&create_tex), reinterpret_cast<void**>(&o_create_tex), "CreateTexture2D", false},
    {DEV_CREATE_PS, reinterpret_cast<void*>(&create_ps), reinterpret_cast<void**>(&o_create_ps), "CreatePixelShader", false},
    {DEV_CREATE_CS, reinterpret_cast<void*>(&create_cs), reinterpret_cast<void**>(&o_create_cs), "CreateComputeShader", false},
    {DEV_CREATE_QUERY, reinterpret_cast<void*>(&create_query), reinterpret_cast<void**>(&o_create_query), "CreateQuery", false},
    {DEV_REMOVED_REASON, reinterpret_cast<void*>(&removed_reason), reinterpret_cast<void**>(&o_removed), "GetDeviceRemovedReason", false},
};

bool install(SPF_UI_API* ui) {
  if (g_installed.load()) return true;
  if (g_failed) return false;
  g_failed = true;                                      // until it works: one try per session
  if (HMODULE rt = GetModuleHandleA("d3d11.dll")) {
    const auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(rt);
    const auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS*>(reinterpret_cast<const uint8_t*>(rt) + dos->e_lfanew);
    g_rt_lo = reinterpret_cast<uintptr_t>(rt);
    g_rt_hi = g_rt_lo + nt->OptionalHeader.SizeOfImage;
  }
  if (!g_rt_lo) { log_line("rinv", "d3d11.dll is not loaded - off"); return false; }
  ID3D11Device* dev = screen::g_dev;                    // the phone screen may have found it already
  if (dev) dev->AddRef();
  else if (ui && ui->UI_CreateTextureFromMemory) {      // else the same way: a 1x1 SPF texture is an SRV on D3D11
    int w = 0, h = 0;
    void* id = ui->UI_CreateTextureFromMemory(screen::PNG_1X1, sizeof screen::PNG_1X1, &w, &h);
    ID3D11ShaderResourceView* srv = nullptr;
    if (id && screen::seh_qi(id, __uuidof(ID3D11ShaderResourceView), reinterpret_cast<void**>(&srv))) {
      srv->GetDevice(&dev);
      srv->Release();
    }
    if (id && ui->UI_DestroyTexture) ui->UI_DestroyTexture(id);
  }
  if (!dev) {
    log_line("rinv", "no D3D11 device (the game renders with DX12 / OpenGL here?): the render inventory needs D3D11 - off");
    return false;
  }
  {
    std::lock_guard<std::mutex> lk(g_ctx_mu);
    add_context(dev, "SPF's device: the display");
  }
  post::set_device(dev);                                // 0.8.79: our pass draws with the same device
  light::set_device(dev);                               // 0.8.83: the live light's buffers on it too
  tone::set_device(dev);                                // 0.8.84: the live tonemap's as well
  {                                                     // 0.8.79: the pass learns the tonemap's inputs from the texture
    ID3D11DeviceContext* ic = nullptr;                  // binds (slot 8) - the cab phone's wrapper, shared, whether or
    dev->GetImmediateContext(&ic);                      // not the phone mode is on
    if (ic) { screen::hook_srv(ic, "the render inventory / our pass"); ic->Release(); }
  }
  g_dvt = *reinterpret_cast<void***>(dev);
  dev->Release();                                       // add_context holds its own reference
  std::string skipped;
  for (auto& h : g_dev_hooks) {                         // the device table: every device of the process goes through it
    void* cur = g_dvt[h.slot];
    h.armed = cur == h.fn;
    if (!h.armed && runtime_ptr(cur)) {
      *h.orig = cur;
      std::atomic_thread_fence(std::memory_order_release);
      h.armed = write_slot(g_dvt, h.slot, h.fn);
    }
    if (!h.armed) skipped += " " + std::string(h.name);
  }
  g_installed_at = std::chrono::steady_clock::now();
  g_installed.store(true, std::memory_order_release);
  g_failed = false;
  log_line("rinv", std::string("render inventory hooks in (read only)") +
                   (skipped.empty() ? "" : "; device entries left to another mod:" + skipped));
  return true;
}

void uninstall() {
  if (g_writer.joinable()) g_writer.join();
  {
    std::lock_guard<std::mutex> lk(g_rec_mu);           // a capture going on stops before its buffers go
    g_phase = 0;
  }
  if (g_installed.load()) {
    for (auto& h : g_dev_hooks) {
      if (h.armed && g_dvt && *h.orig && g_dvt[h.slot] == h.fn) write_slot(g_dvt, h.slot, *h.orig);
      h.armed = false;
    }
    const int n = g_nctx.load();
    for (int k = 0; k < n; ++k) {
      Ctx& x = g_ctx[k];
      for (int i = 0; i < N_HOOKS; ++i) {               // the runtime (or someone after us) holds an entry: left alone
        void* o = x.orig[i].load();
        if (x.managed[i] && o && x.vt[g_hooks[i].slot] == g_hooks[i].fn) write_slot(x.vt, g_hooks[i].slot, o);
      }
    }
  }
  for (auto& d : g_dumps) if (d.st) { d.st->Release(); d.st = nullptr; }
  const int n = g_nctx.load();
  for (int k = 0; k < n; ++k) {
    if (g_ctx[k].c1) { g_ctx[k].c1->Release(); g_ctx[k].c1 = nullptr; }
    if (g_ctx[k].dev) { g_ctx[k].dev->Release(); g_ctx[k].dev = nullptr; }
    g_ctx[k].c = nullptr;
  }
  g_nctx = 0;
  g_installed = false;
}

// --- the file ------------------------------------------------------------------------------------------------------
std::string floats(const std::vector<uint8_t>& d, UINT base) {
  std::string out;
  const size_t n = (std::min)(d.size(), (size_t)2048) / 4;
  char b[96];
  auto word = [&](size_t i) { uint32_t u = 0; std::memcpy(&u, d.data() + i * 4, 4); return u; };
  auto row = [&](size_t r) {                       // 4 floats (or raw words where a float makes no sense)
    std::snprintf(b, sizeof b, "\n        +%04zx:", base + r * 16);
    out += b;
    for (size_t i = r * 4; i < (std::min)(n, r * 4 + 4); ++i) {
      const uint32_t u = word(i);
      float f = 0;
      std::memcpy(&f, &u, 4);
      if (u == 0) std::snprintf(b, sizeof b, " %12s", "0");
      else if (!std::isfinite(f) || std::fabs(f) < 1e-20f || std::fabs(f) > 1e12f) std::snprintf(b, sizeof b, "   0x%08x", u);
      else std::snprintf(b, sizeof b, " %12.6g", f);
      out += b;
    }
  };
  const size_t rows = (n + 3) / 4;
  for (size_t r = 0; r < rows;) {
    size_t z = r;                                  // a run of all-zero rows is one line
    while (z < rows) {
      bool zero = true;
      for (size_t i = z * 4; i < (std::min)(n, z * 4 + 4); ++i) zero = zero && word(i) == 0;
      if (!zero) break;
      ++z;
    }
    if (z - r >= 2) {
      std::snprintf(b, sizeof b, "\n        +%04zx .. +%04zx: all 0", base + r * 16, base + z * 16 - 1);
      out += b;
      r = z;
      continue;
    }
    row(r);
    ++r;
  }
  if (d.size() > 2048) out += "\n        ... (" + std::to_string(d.size()) + " B, the first 2048 shown)";
  return out;
}

void request() { g_want = true; }

// the capture is over and read back (or the wait ran out): the file, written on a thread
void finish(float vw, float vh) {
  std::lock_guard<std::mutex> lk(g_rec_mu);
  for (auto& d : g_dumps)                               // what no context read back in time
    if (d.st) { d.st->Release(); d.st = nullptr; }
  std::ostringstream h;
  h.setf(std::ios::fixed);
  h.precision(2);
  const auto now = std::chrono::system_clock::now();
  const std::time_t tt = std::chrono::system_clock::to_time_t(now);
  std::tm tmv{};
  localtime_s(&tmv, &tt);
  char stamp[32], file_stamp[32];
  std::strftime(stamp, sizeof stamp, "%Y-%m-%d %H:%M:%S", &tmv);
  std::strftime(file_stamp, sizeof file_stamp, "%Y%m%d_%H%M%S", &tmv);
  h << "Trucker Life - render inventory (F0 of the volumetric light plan; read only)   " << stamp << "\n";
  h << "screen " << (int)vw << "x" << (int)vh;
  float cx = 0, cy = 0, cz = 0;
  if (g_cam && g_cam->Cam_GetCameraWorldCoordinates && g_cam->Cam_GetCameraWorldCoordinates(&cx, &cy, &cz))
    h << "; camera (SPF) " << cx << " " << cy << " " << cz;
  {
    std::lock_guard<std::mutex> lk2(g_state_mutex);
    if (g_state.have_truck_data) {
      const auto& p = g_state.truck_data.world_placement;
      h << "; truck " << p.position.x << " " << p.position.y << " " << p.position.z << " heading " << p.orientation.heading;
    }
    if (g_state.have_game_time) h << "; game time " << g_state.game_time << " min (day minute " << g_state.game_time % 1440 << ")";
  }
  h << "\n";
  const int nctx = g_nctx.load();
  h << "contexts wrapped:";
  for (int k = 0; k < nctx; ++k) {
    std::string left;
    for (int i = 0; i < N_HOOKS; ++i) if (!g_ctx[k].managed[i]) left += " " + std::string(g_hooks[i].name);
    void* p8 = g_ctx[k].vt ? g_ctx[k].vt[8] : nullptr;   // the cab phone's draw-time swap lives there (screen_stream.hpp)
    h << "\n  [#" << (k + 1) << "] " << g_ctx[k].how << " - " << g_ctx_draws[k] << " draws recorded"
      << (left.empty() ? std::string() : "; left to another mod:" + left) << "; PSSetShaderResources: "
      << (p8 == reinterpret_cast<void*>(&screen::ps_set_srv) ? "ours (the phone)" : runtime_ptr(p8) ? "the runtime's" : "another mod's");
  }
  if (nctx < 2) h << "\n  (no second device seen - this game may render and present on one, or it made nothing while we waited)";
  h << "\n";
  const long secs = (long)std::chrono::duration_cast<std::chrono::seconds>(std::chrono::steady_clock::now() - g_installed_at).count();
  h << "shaders the game made since our hooks went in (" << secs << " s ago): pixel " << g_ps_made.load() << ", compute "
    << g_cs_made.load() << "\n";
  const double ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - g_rec_t0).count();
  long known = 0;
  {
    std::lock_guard<std::mutex> lk3(g_sh_mu);
    for (void* p : g_seen_ps) if (g_sh.count(p)) ++known;
  }
  h << "this capture (" << (long)ms << " ms incl. the read-back, slowed by the recording): " << g_entries.size() << " entries, "
    << g_draws << " draws (" << g_small << " small = full-screen candidates), " << g_dispatches << " dispatches, " << g_clears
    << " clears, " << g_lists << " command lists executed"
    << (g_dropped ? ", " + std::to_string(g_dropped) + " calls past the entry limit not listed" : std::string()) << "\n";
  h << "pixel shaders used: " << g_seen_ps.size() << " (" << known << " known by their code, " << (long)g_seen_ps.size() - known
    << " made before our hooks); compute shaders used: " << g_seen_cs.size() << "\n";
  h << "state calls seen while recording: PSSetShader " << g_n_ps.load() << ", Map " << g_n_map.load() << ", OMSetRenderTargets "
    << g_n_om.load() << ", RSSetViewports " << g_n_vp.load() << ", Flush " << g_n_flush.load() << "\n";
  h << "work wrappers put (back) in " << g_rearms.load() << " times (the runtime rewrites them every frame): "
    << reverted_names() << "\n";
  char dx[MAX_PATH] = {};
  HMODULE dxm = GetModuleHandleA("dxgi.dll");
  if (dxm) GetModuleFileNameA(dxm, dx, MAX_PATH);
  std::string dxs(dx);
  std::string low(dxs);
  for (auto& ch : low) ch = (char)std::tolower((unsigned char)ch);
  h << "dxgi.dll: " << (dxs.empty() ? std::string("?") : dxs)
    << (low.find("\\system32\\") == std::string::npos && !dxs.empty() ? "   <- NOT the system one: a proxy (Snowymoon / ReShade?)" : "")
    << "\n";
  h << "reading: [#n] = the context (above); R<n> = a texture/buffer (table at the end); t# textures, b# constant buffers "
       "(bytes), D<n> = a constant buffer copied at that draw (floats at the end); PS ?xxxxxx = a shader made before our hooks.\n\n";

  // the capture
  std::ostringstream f;
  std::map<void*, std::pair<long, int>> ps_use;               // shader -> draws, passes
  for (size_t i = 0; i < g_entries.size(); ++i) {
    const Entry& e = g_entries[i];
    f << "#" << (i + 1) << " ";
    if (nctx > 1) f << "[#" << (e.ctx + 1) << "] ";
    if (!e.pass) { f << e.head << "\n"; continue; }
    f << "PASS  " << e.head << "  - " << e.draws << " draws" << (e.quads ? " (" + std::to_string(e.quads) + " small)" : std::string())
      << "\n";
    for (const auto& u : e.ps) {
      f << "      " << shader_name(u.ps, 'P') << " x" << u.draws;
      if (u.elems) f << " (" << u.elems << " vertices/indices)";
      if (u.sets.size() > 1) f << ", " << u.sets.size() << " texture sets";
      f << "   " << u.first;
      if (!u.dumps.empty()) {
        f << "  dumps";
        for (int d : u.dumps) f << " D" << d;
      }
      f << "\n";
      auto& pu = ps_use[u.ps];
      pu.first += u.draws;
      pu.second += 1;
    }
    if (e.ps.size() >= 48) f << "      (more shaders in this pass not listed)\n";
  }
  f << "\nTEXTURES AND BUFFERS\n";
  std::vector<std::pair<int, std::string>> rs;
  for (const auto& kv : g_res) rs.emplace_back(kv.second.id, kv.second.desc);
  std::sort(rs.begin(), rs.end());
  for (const auto& r : rs) f << "  R" << r.first << "  " << r.second << "\n";
  f << "\nSHADERS USED (draws, passes; reflection when we saw the game make it)\n";
  {
    std::lock_guard<std::mutex> lk3(g_sh_mu);
    for (const auto& kv : ps_use) {
      auto it = g_sh.find(kv.first);
      f << "  " << shader_name_unlocked(kv.first, 'P', it) << "  " << kv.second.first << " draws in " << kv.second.second
        << " passes";
      if (it != g_sh.end()) f << ", " << it->second.bytes << " B\n        " << it->second.refl;
      f << "\n";
    }
    for (void* p : g_seen_cs) {
      auto it = g_sh.find(p);
      f << "  " << shader_name_unlocked(p, 'C', it);
      if (it != g_sh.end()) f << "  " << it->second.bytes << " B\n        " << it->second.refl;
      f << "\n";
    }
  }
  f << "\nCONSTANT BUFFERS AT THE SMALL DRAWS (as the shader saw them)\n";
  std::map<std::vector<uint8_t>, int> seen;
  for (const auto& d : g_dumps) {
    f << "  D" << d.id << "  entry #" << d.entry << "  b" << d.slot << "  " << d.bytes << " B" << (d.first ? " from +" + std::to_string(d.first) : std::string());
    if (d.data.empty()) { f << "  (not read back)\n"; continue; }
    auto it = seen.find(d.data);
    if (it != seen.end()) { f << "  = D" << it->second << "\n"; continue; }
    seen[d.data] = d.id;
    f << floats(d.data, 0) << "\n";
  }
  const std::string base = module_directory() + "\\logs\\render_inventory_" + file_stamp;
  std::string path = base + ".txt";
  for (int k = 2; k < 50 && GetFileAttributesA(path.c_str()) != INVALID_FILE_ATTRIBUTES; ++k)
    path = base + "_" + std::to_string(k) + ".txt";        // two captures in one second keep both
  std::string text = h.str() + f.str();
  const size_t entries = g_entries.size(), shaders = g_seen_ps.size();
  const long draws = g_draws;
  // let the capture's record go before the file is written (a second capture starts clean)
  g_entries.clear(); g_res.clear(); g_dumps.clear(); g_seen_ps.clear(); g_seen_cs.clear();
  g_phase = 0;
  if (g_writer.joinable()) g_writer.join();
  g_writer = std::thread([path, text = std::move(text), entries, shaders, draws] {
    try {                                             // an exception out of a thread ends the game: none leaves here
      FILE* fp = nullptr;
      if (fopen_s(&fp, path.c_str(), "wb") == 0 && fp) {
        std::fwrite(text.data(), 1, text.size(), fp);
        std::fclose(fp);
        log_line("rinv", "capture written: " + path + " (" + std::to_string(entries) + " entries, " + std::to_string(draws) +
                         " draws, " + std::to_string(shaders) + " pixel shaders)");
        snapshot_and_queue("rinv", "{\"ok\":true,\"entries\":" + std::to_string(entries) + ",\"draws\":" + std::to_string(draws) + "}");
      } else {
        log_line("rinv", "could not write " + path);
        snapshot_and_queue("rinv", "{\"ok\":false}");
      }
    } catch (...) {
    }
  });
}

void begin_recording(const char* note) {
  std::lock_guard<std::mutex> lk(g_rec_mu);
  g_entries.clear(); g_res.clear(); g_dumps.clear(); g_seen_ps.clear(); g_seen_cs.clear();
  g_draws = g_small = g_dispatches = g_clears = g_lists = g_dropped = 0;
  for (auto& n : g_ctx_draws) n = 0;
  g_res_next = 1;
  g_rearms = 0;
  g_reverted = 0;
  g_n_ps = 0; g_n_map = 0; g_n_om = 0; g_n_vp = 0; g_n_flush = 0;
  g_frames_left = 3;                                    // three overlay frames: wherever SPF calls us in a frame
  g_rec_t0 = std::chrono::steady_clock::now();
  g_phase = 1;                                          // each context puts its work wrappers in at its next state call
  log_line("rinv", std::string("recording (") + std::to_string(g_nctx.load()) + " contexts)" + note);
}

void start(SPF_UI_API* ui) {
  if (!install(ui)) { snapshot_and_queue("rinv", "{\"ok\":false,\"why\":\"no_d3d11\"}"); return; }
  if (g_nctx.load() > 1 || g_waited_once) { begin_recording(""); return; }
  g_wait_t0 = std::chrono::steady_clock::now();         // the renderer's device shows up at its next creation call
  g_phase = 3;
  log_line("rinv", "waiting for the renderer's device (20 s at most)");
}

// the overlay's thread, at the top of every overlay frame (SPF's UI frame)
void frame(SPF_UI_API* ui, float vw, float vh) {
  const int ph = g_phase.load();
  if (ph == 1) {
    std::lock_guard<std::mutex> lk(g_rec_mu);
    if (--g_frames_left > 0) {
      if (g_entries.size() < MAX_ENTRIES && g_nctx.load() > 0) new_entry(g_ctx[0], "--- overlay frame boundary (SPF UI callback) ---");
      return;
    }
    g_phase = 2;                                        // the contexts read their copies back on their own threads
    g_readback_frames = 0;
    return;
  }
  if (ph == 2) {
    bool done = true;
    {
      std::lock_guard<std::mutex> lk(g_rec_mu);
      for (const auto& d : g_dumps) done = done && d.read;
    }
    if (!done && ++g_readback_frames < 90) return;
    try {
      finish(vw, vh);
    } catch (...) {                                   // nothing of ours may ever throw into the game
      g_phase = 0;
      log_line("rinv", "the capture could not be written");
    }
    return;
  }
  if (ph == 3) {
    const bool found = g_nctx.load() > 1;
    if (found || std::chrono::steady_clock::now() - g_wait_t0 > std::chrono::seconds(g_wait_seconds)) {
      g_waited_once = true;
      begin_recording(found ? "" : " - no second device seen in 20 s");
    }
    return;
  }
  {                                                     // a capture asked by a file too (tests without the app)
    static std::chrono::steady_clock::time_point last_poll{};
    const auto now = std::chrono::steady_clock::now();
    if (now - last_poll > std::chrono::seconds(1)) {
      last_poll = now;
      const std::string req = module_directory() + "\\logs\\rinv_capture.request";
      if (GetFileAttributesA(req.c_str()) != INVALID_FILE_ATTRIBUTES && DeleteFileA(req.c_str())) {
        g_want = true;
        log_line("rinv", "capture asked by file (logs\\rinv_capture.request)");
      }
      const std::string pr = module_directory() + "\\logs\\post.request";   // 0.8.79: "POST ..." by file too
      if (GetFileAttributesA(pr.c_str()) != INVALID_FILE_ATTRIBUTES) {
        std::string cmd;
        if (FILE* fp = std::fopen(pr.c_str(), "rb")) {
          char buf[512] = {};
          const size_t got = std::fread(buf, 1, sizeof buf - 1, fp);
          std::fclose(fp);
          cmd.assign(buf, got);
        }
        if (DeleteFileA(pr.c_str())) {
          while (!cmd.empty() && (cmd.back() == '\n' || cmd.back() == '\r' || cmd.back() == ' ')) cmd.pop_back();
          log_line("post", "asked by file: " + cmd);
          post::handle(cmd);
        }
      }
    }
  }
  if ((post::g_on.load(std::memory_order_relaxed) || light::g_on.load(std::memory_order_relaxed) ||
       tone::g_on.load(std::memory_order_relaxed)) && !g_installed.load())
    install(ui);                                   // 0.8.79: the pass needs the hooks; 0.8.83 / 0.8.84: the live light / tonemap too
  if (!g_want.exchange(false)) return;
  try {
    start(ui);
  } catch (...) {
    log_line("rinv", "the capture could not start");
  }
}

}  // namespace rinv
#endif
