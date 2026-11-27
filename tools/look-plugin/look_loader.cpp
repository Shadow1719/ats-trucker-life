// look_loader.cpp: DEV ONLY (the sandbox), never in a player's package. An SPF plugin named TruckerLifeLook that holds
// the real plugin as look_impl.dll next to it and swaps it while the game runs: when look_impl.dll changes, the running
// copy is told to unload (it puts every wrapped entry back, waits for draws inside it to leave, frees its GPU objects),
// is freed, and the new one is loaded from a fresh copy (the file itself stays free for the next build).
// the maintainer 2026-11-10: "Poti face asta live" - no game restart per build.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <SPF/SPF_API/SPF_Plugin.h>
#include <SPF/SPF_API/SPF_Manifest_API.h>
#include <cstdio>
#include <string>

namespace {
std::string g_dir;
HMODULE g_impl = nullptr;
SPF_Plugin_Exports g_x{};
const SPF_Load_API* g_load = nullptr;
SPF_UI_API* g_ui = nullptr;
const SPF_Core_API* g_core = nullptr;
FILETIME g_stamp{};
unsigned long g_frame = 0, g_gen = 0;

void note(const std::string& s) {
  FILE* f = nullptr;
  // its own file: the plugin holds TruckerLifeLook.log
  if (fopen_s(&f, (g_dir + "\\look_loader.log").c_str(), "ab") == 0 && f) { std::fprintf(f, "[loader] %s\n", s.c_str()); std::fclose(f); }
}
bool stamp(FILETIME& out) {
  WIN32_FILE_ATTRIBUTE_DATA a{};
  if (!GetFileAttributesExA((g_dir + "\\look_impl.dll").c_str(), GetFileExInfoStandard, &a)) return false;
  out = a.ftLastWriteTime;
  return true;
}
void unload_impl() {
  if (!g_impl) return;
  if (g_x.OnUnload) g_x.OnUnload();
  FreeLibrary(g_impl);
  g_impl = nullptr;
  g_x = {};
}
bool load_impl() {
  FILETIME t{};
  if (!stamp(t)) { note("no look_impl.dll next to the loader"); return false; }
  const std::string live = g_dir + "\\look_impl_live" + std::to_string(++g_gen % 2) + ".dll";
  if (!CopyFileA((g_dir + "\\look_impl.dll").c_str(), live.c_str(), FALSE)) { note("could not copy look_impl.dll"); return false; }
  g_impl = LoadLibraryA(live.c_str());
  auto get = g_impl ? reinterpret_cast<bool (*)(SPF_Plugin_Exports*)>(GetProcAddress(g_impl, "LookImpl_Get")) : nullptr;
  if (!get || !get(&g_x)) { note("look_impl.dll did not load"); if (g_impl) FreeLibrary(g_impl); g_impl = nullptr; return false; }
  g_stamp = t;
  if (g_x.OnLoad) g_x.OnLoad(g_load);
  if (g_ui && g_x.OnRegisterUI) g_x.OnRegisterUI(g_ui);
  if (g_core && g_x.OnActivated) g_x.OnActivated(g_core);
  note("look_impl.dll loaded (#" + std::to_string(g_gen) + ")");
  return true;
}

void OnLoad(const SPF_Load_API* l) {
  char path[MAX_PATH] = {};
  HMODULE self = nullptr;
  GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, reinterpret_cast<LPCSTR>(&note), &self);
  GetModuleFileNameA(self, path, MAX_PATH);
  g_dir = path;
  g_dir.resize(g_dir.find_last_of("\\/"));
  g_load = l;
  load_impl();
}
void OnRegisterUI(SPF_UI_API* ui) { g_ui = ui; if (g_x.OnRegisterUI) g_x.OnRegisterUI(ui); }
void OnActivated(const SPF_Core_API* c) { g_core = c; if (g_x.OnActivated) g_x.OnActivated(c); }
void OnUpdate() {
  if (++g_frame % 60 == 0) {                         // a new build: wait until the file has stopped changing
    FILETIME t{};
    static FILETIME seen{};
    static int stable = 0;
    if (stamp(t) && CompareFileTime(&t, &g_stamp) != 0) {
      if (CompareFileTime(&t, &seen) == 0) ++stable; else { seen = t; stable = 0; }
      if (stable >= 1) { note("a new look_impl.dll: swapping it in"); unload_impl(); load_impl(); stable = 0; }
    }
  }
  if (g_x.OnUpdate) g_x.OnUpdate();
}
void OnUnload() { unload_impl(); }

void BuildManifest(SPF_Manifest_Builder_Handle* h, const SPF_Manifest_Builder_API* api) {
  if (!h || !api) return;
  api->Info_SetName(h, "TruckerLifeLook");
  api->Info_SetVersion(h, "0.3.0-dev");
  api->Info_SetMinFrameworkVersion(h, "1.2.5");
  api->Info_SetAuthor(h, "ATS Trucker Life");
  api->Info_SetDescriptionLiteral(h, "Trucker Life Look (dev loader: reloads look_impl.dll while the game runs).");
  api->Defaults_SetLogging(h, "info", false);
}
}  // namespace

extern "C" {
SPF_PLUGIN_EXPORT bool SPF_GetManifestAPI(SPF_Manifest_API* out) {
  if (!out) return false;
  out->BuildManifest = BuildManifest;
  return true;
}
SPF_PLUGIN_EXPORT bool SPF_GetPlugin(SPF_Plugin_Exports* out) {
  if (!out) return false;
  out->OnLoad = OnLoad; out->OnUnload = OnUnload; out->OnUpdate = OnUpdate; out->OnRegisterUI = OnRegisterUI; out->OnActivated = OnActivated;
  out->OnSettingChanged = nullptr; out->OnGameWorldReady = nullptr; out->OnLanguageChanged = nullptr; out->OnWorldUnloaded = nullptr;
  return true;
}
}
