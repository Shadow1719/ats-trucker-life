// Trucker Life - ReShade add-on (prototype, 2026-10-30).
// Feeds what the Trucker Life app knows about the driver into our own ReShade effect (shaders/TL_Fatigue.fx):
// the app writes a small named shared-memory block once a second (tl_block.hpp), this add-on reads it before ReShade
// draws its effects and sets every uniform whose annotation says  source = "trucker_life"; field = "<name>".
// Nothing else: no game memory, no hooks of its own - only the official ReShade add-on API (headers: ReShade 6.0.0,
// BSD-3-Clause, third_party/reshade). No app running / an old or missing block / switched off in the app = every
// value eases back to 0, and the effect leaves the picture untouched.
#include <windows.h>

#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

#include <reshade.hpp>

#include "tl_block.hpp"

namespace {
constexpr float EASE_S = 3.0f;           // the value follows the app's over ~3 s (the app writes once a second)
constexpr float LIGHT_EASE_S = 10.0f;    // the live light: the weather changes the light slowly

tlblock::Reader g_reader;

struct Field {
  reshade::api::effect_uniform_variable var;
  int which;                             // tlblock::Reader::targets' index
};
std::vector<Field> g_fields;
bool g_fields_known = false;
float g_now[tlblock::NVALUES] = {};
const char* const FIELDS[tlblock::NVALUES] = {"fatigue", "blur", "desat", "exposure", "contrast", "sat", "warmth", "haze"};
uint64_t g_last_tick = 0;

void find_fields(reshade::api::effect_runtime* rt) {
  g_fields.clear();
  rt->enumerate_uniform_variables(nullptr, [](reshade::api::effect_runtime* r, reshade::api::effect_uniform_variable v) {
    char source[32] = {}, field[32] = {};
    if (!r->get_annotation_string_from_uniform_variable(v, "source", source) || std::strcmp(source, "trucker_life") != 0)
      return;
    r->get_annotation_string_from_uniform_variable(v, "field", field);
    int which = -1;
    for (int i = 0; i < tlblock::NVALUES; ++i)
      if (std::strcmp(field, FIELDS[i]) == 0) which = i;
    if (which >= 0) g_fields.push_back({v, which});
  });
  g_fields_known = true;
}

void on_reloaded(reshade::api::effect_runtime*) { g_fields_known = false; }   // the handles die with a reload

void on_begin_effects(reshade::api::effect_runtime* rt, reshade::api::command_list*, reshade::api::resource_view,
                      reshade::api::resource_view) {
  if (!g_fields_known) find_fields(rt);
  if (g_fields.empty()) return;          // our effect is not loaded: nothing to do (not even the block)
  float to[tlblock::NVALUES];
  g_reader.targets(to);
  const uint64_t now = GetTickCount64();
  const float dt = g_last_tick ? float(now - g_last_tick) / 1000.0f : 0.0f;
  g_last_tick = now;
  for (int i = 0; i < tlblock::NVALUES; ++i) {
    const float k = dt <= 0 ? 0.0f : 1.0f - std::exp(-dt / (i >= 3 ? LIGHT_EASE_S : EASE_S));
    g_now[i] += (to[i] - g_now[i]) * k;
    if (std::fabs(g_now[i]) < 1e-4f && to[i] == 0.0f) g_now[i] = 0.0f;
  }
  for (const Field& f : g_fields) rt->set_uniform_value_float(f.var, &g_now[f.which], 1);
}

void on_destroy_runtime(reshade::api::effect_runtime*) {
  g_fields.clear();
  g_fields_known = false;
}
}  // namespace

extern "C" __declspec(dllexport) const char* NAME = "Trucker Life";
extern "C" __declspec(dllexport) const char* DESCRIPTION =
    "Trucker Life's driver state and live light for its own effects: TL_Fatigue.fx (tired = a slightly greyer, softer "
    "picture) and TL_LiveLight.fx (the light follows the real weather and the sun). Off when the app is not running.";

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID) {
  switch (reason) {
    case DLL_PROCESS_ATTACH:
      if (!reshade::register_addon(module)) return FALSE;
      reshade::register_event<reshade::addon_event::reshade_begin_effects>(on_begin_effects);
      reshade::register_event<reshade::addon_event::reshade_reloaded_effects>(on_reloaded);
      reshade::register_event<reshade::addon_event::destroy_effect_runtime>(on_destroy_runtime);
      break;
    case DLL_PROCESS_DETACH:
      reshade::unregister_addon(module);
      g_reader.close();
      break;
  }
  return TRUE;
}
