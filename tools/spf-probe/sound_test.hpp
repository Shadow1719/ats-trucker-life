// 0.7.9: the game's sound engine, first look (the player: "the CB from the dash, the radio from the speakers, the officer
// from the left - muffled with the window closed").
//
// * What the game has - SPF's sound API (SPF 1.2.3, FMOD Studio behind it): buses, VCAs, global parameters (the
//   ETS2 cabin-radio project reads cabin_rot / wnd_left / wnd_right / cabin_out), banks and every event, written to
//   %LOCALAPPDATA%\ATSDriverExpenses\game_sound.txt.
// * A sound of our own through the game's engine - SPF plays only events from banks, so the FMOD core system is taken
//   from a live game event (EventInstance::getChannelGroup -> ChannelGroup::getSystemObject, the game's own fmod.dll /
//   fmodstudio.dll, looked up at run time) and a WAV file is played on it, positioned relative to the head
//   (x right, y up, z forward - the test says whether the game's FMOD is left- or right-handed).
//
// Game thread only (the game may run FMOD thread-unsafe). Nothing of the game's is changed: no bus, VCA or parameter
// is set.
#pragma once
#include <SPF/SPF_API/SPF_Sound_API.h>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <map>
#include <string>
#include <vector>
#ifdef _WIN32
#include <windows.h>
#endif

namespace snd {

constexpr unsigned kLoopOff = 0x1, k3D = 0x10, kCreateSample = 0x100, kHeadRelative = 0x40000;

struct Fmod {
  using GetCG = int (*)(void*, void**);
  using GetSys = int (*)(void*, void**);
  using CreateSound = int (*)(void*, const char*, unsigned, void*, void**);
  using PlaySound = int (*)(void*, void*, void*, int, void**);
  using Set3D = int (*)(void*, const float*, const float*);
  using MinMax = int (*)(void*, float, float);
  using SetVol = int (*)(void*, float);
  using SetPaused = int (*)(void*, int);
  using IsPlaying = int (*)(void*, int*);
  using Release = int (*)(void*);
  using Version = int (*)(void*, unsigned*, unsigned*);
  using SetPitch = int (*)(void*, float);           // 0.9.23: the flat tyre's loop follows the wheel's turning
  using Stop = int (*)(void*);
  GetCG inst_cg = nullptr; GetSys cg_sys = nullptr; CreateSound create = nullptr; PlaySound play = nullptr;
  Set3D set3d = nullptr; MinMax minmax = nullptr; SetVol vol = nullptr; SetPaused paused = nullptr;
  IsPlaying playing = nullptr; Release release = nullptr; Version version = nullptr;
  SetPitch pitch = nullptr; Stop stop = nullptr;
  bool tried = false, ok = false;

  bool load() {
    if (tried) return ok;
    tried = true;
#ifdef _WIN32
    HMODULE core = GetModuleHandleW(L"fmod.dll"), studio = GetModuleHandleW(L"fmodstudio.dll");
    if (!core || !studio) return false;
    auto c = [&](const char* n) { return reinterpret_cast<void*>(GetProcAddress(core, n)); };
    inst_cg = reinterpret_cast<GetCG>(GetProcAddress(studio, "FMOD_Studio_EventInstance_GetChannelGroup"));
    cg_sys = reinterpret_cast<GetSys>(c("FMOD_ChannelGroup_GetSystemObject"));
    create = reinterpret_cast<CreateSound>(c("FMOD_System_CreateSound"));
    play = reinterpret_cast<PlaySound>(c("FMOD_System_PlaySound"));
    set3d = reinterpret_cast<Set3D>(c("FMOD_Channel_Set3DAttributes"));
    minmax = reinterpret_cast<MinMax>(c("FMOD_Channel_Set3DMinMaxDistance"));
    vol = reinterpret_cast<SetVol>(c("FMOD_Channel_SetVolume"));
    paused = reinterpret_cast<SetPaused>(c("FMOD_Channel_SetPaused"));
    playing = reinterpret_cast<IsPlaying>(c("FMOD_Channel_IsPlaying"));
    release = reinterpret_cast<Release>(c("FMOD_Sound_Release"));
    version = reinterpret_cast<Version>(c("FMOD_System_GetVersion"));
    pitch = reinterpret_cast<SetPitch>(c("FMOD_Channel_SetPitch"));
    stop = reinterpret_cast<Stop>(c("FMOD_Channel_Stop"));
    ok = inst_cg && cg_sys && create && play && set3d && minmax && vol && paused && playing && release;
#endif
    return ok;
  }
};

inline std::string out_dir() {
#ifdef _WIN32
  char root[MAX_PATH] = {0};
  DWORD n = GetEnvironmentVariableA("LOCALAPPDATA", root, MAX_PATH);
  if (!n || n >= MAX_PATH) return {};
  std::string dir = std::string(root) + "\\" + tl_data_dir();
  CreateDirectoryA(dir.c_str(), nullptr);
  return dir;
#else
  return {};
#endif
}

// Three short 880 Hz beeps, mono 16-bit (3D sounds must be mono to be positioned).
inline std::string beep_file() {
  const std::string dir = out_dir();
  if (dir.empty()) return {};
  const std::string path = dir + "\\probe_beep.wav";
  const int rate = 44100;
  std::vector<int16_t> pcm;
  for (int b = 0; b < 3; ++b) {
    const int on = rate * 12 / 100, off = rate * 8 / 100;
    for (int i = 0; i < on; ++i) {
      double env = std::fmin(1.0, std::fmin(i, on - i) / 400.0);
      pcm.push_back(static_cast<int16_t>(9000 * env * std::sin(2 * 3.14159265358979 * 880 * i / rate)));
    }
    pcm.insert(pcm.end(), off, 0);
  }
  FILE* f = nullptr;
  if (fopen_s(&f, path.c_str(), "wb") || !f) return {};
  auto u32 = [&](uint32_t v) { fwrite(&v, 4, 1, f); };
  auto u16 = [&](uint16_t v) { fwrite(&v, 2, 1, f); };
  const uint32_t bytes = static_cast<uint32_t>(pcm.size() * 2);
  fwrite("RIFF", 1, 4, f); u32(36 + bytes); fwrite("WAVEfmt ", 1, 8, f);
  u32(16); u16(1); u16(1); u32(rate); u32(rate * 2); u16(2); u16(16);
  fwrite("data", 1, 4, f); u32(bytes); fwrite(pcm.data(), 2, pcm.size(), f);
  fclose(f);
  return path;
}

struct Live { void* channel; void* sound; };

struct Tester {
  Fmod fm;
  void* system = nullptr;          // the game's FMOD core system
  std::vector<Live> live;
  bool watch = false;
  double last_watch = 0;
  // 0.9.23: one looping sound; 0.9.26: several, by name ("tyre" the flat tyre rolling, "hum" the fridge running)
  struct LoopCh { void* ch = nullptr; void* snd = nullptr; std::string path; };
  std::map<std::string, LoopCh> loops;

  bool looping(const std::string& name) const { auto i = loops.find(name); return i != loops.end() && i->second.ch; }
  // started / moved / its volume and pitch each frame; "" = ok
  std::string loop(const SPF_Sound_API* a, const std::string& path, float x, float y, float z, float volume, float pitch,
                   const std::string& name = "tyre") {
    std::string why;
    if (path.empty() || volume <= 0.001f) { loop_off(name); return {}; }
    void* sys = core(a, why);
    if (!sys) return why;
    LoopCh& L = loops[name];
    int on = 0;
    if (L.ch && (path != L.path || fm.playing(L.ch, &on) != 0 || !on)) loop_off(name);
    LoopCh& M = loops[name];
    if (!M.ch) {
      void* sound = nullptr;
      int rc = fm.create(sys, path.c_str(), 0x2 /* FMOD_LOOP_NORMAL */ | k3D | kCreateSample | kHeadRelative, nullptr, &sound);
      if (rc != 0 || !sound) return "createSound rc=" + std::to_string(rc) + " " + path;
      void* ch = nullptr;
      rc = fm.play(sys, sound, nullptr, 1, &ch);
      if (rc != 0 || !ch) { fm.release(sound); return "playSound rc=" + std::to_string(rc); }
      fm.minmax(ch, 2.0f, 50.0f);
      M.ch = ch; M.snd = sound; M.path = path;
      fm.paused(ch, 0);
    }
    const float pos[3] = {-x, y, z}, vel[3] = {0, 0, 0};   // x mirrored, as for play()
    fm.set3d(M.ch, pos, vel);
    fm.vol(M.ch, volume);
    if (fm.pitch) fm.pitch(M.ch, pitch);
    return {};
  }
  void loop_off(const std::string& name = "tyre") {
    auto i = loops.find(name);
    if (i == loops.end()) return;
    if (i->second.ch && fm.stop) fm.stop(i->second.ch);
    if (i->second.snd) fm.release(i->second.snd);
    loops.erase(i);
  }

  // The core system, from any live game event that has a channel group.
  void* core(const SPF_Sound_API* a, std::string& why) {
    if (system) return system;
    if (!fm.load()) { why = "fmod.dll / fmodstudio.dll functions not found"; return nullptr; }
    if (!a || !a->SND_IsReady || !a->SND_IsReady()) { why = "SPF sound not ready"; return nullptr; }
    const int n = a->SND_GetEventCount ? a->SND_GetEventCount() : 0;
    for (int i = 0; i < n && !system; ++i) {
      const int k = a->SND_GetEventLiveInstanceCount ? a->SND_GetEventLiveInstanceCount(i) : 0;
      for (int j = 0; j < k && !system; ++j) {
        void* inst = a->SND_GetEventLiveInstance(i, j);
        void* cg = nullptr; void* sys = nullptr;
        if (inst && fm.inst_cg(inst, &cg) == 0 && cg && fm.cg_sys(cg, &sys) == 0 && sys) system = sys;
      }
    }
    if (!system) why = "no live game event with a channel group (drive a bit, engine on)";
    return system;
  }

  // x right, y up, z forward (metres, head-relative). Returns "" or why not.
  std::string play(const SPF_Sound_API* a, const std::string& path, float x, float y, float z, float volume,
                   std::string& info) {
    std::string why;
    void* sys = core(a, why);
    if (!sys) return why;
    if (live.size() >= 16) return "16 sounds already playing";
    void* sound = nullptr;
    int rc = fm.create(sys, path.c_str(), kLoopOff | k3D | kCreateSample | kHeadRelative, nullptr, &sound);
    if (rc != 0 || !sound) return "createSound rc=" + std::to_string(rc) + " " + path;
    void* ch = nullptr;
    rc = fm.play(sys, sound, nullptr, 1, &ch);
    if (rc != 0 || !ch) { fm.release(sound); return "playSound rc=" + std::to_string(rc); }
    // 0.8.1: the game's FMOD is mirrored on X for head-relative sounds - verified 2026-10-19 by recording the output
    // (WASAPI loopback): x = -1.5 came out of the RIGHT speaker. So our x (right = +) is flipped here.
    const float pos[3] = {-x, y, z}, vel[3] = {0, 0, 0};
    const int r3 = fm.set3d(ch, pos, vel);
    fm.minmax(ch, 2.0f, 50.0f);                  // 0.8.17: full volume within 2 m (the window, 1.3 m: was ~40 %)
    fm.vol(ch, volume);
    fm.paused(ch, 0);
    live.push_back({ch, sound});
    unsigned ver = 0, build = 0;
    if (fm.version) fm.version(sys, &ver, &build);
    char buf[160];
    std::snprintf(buf, sizeof(buf), "fmod %x.%02x.%02x, pos %.1f %.1f %.1f, vol %.2f, set3d rc=%d",
                  ver >> 16, (ver >> 8) & 0xff, ver & 0xff, x, y, z, volume, r3);
    info = buf;
    return {};
  }

  // Free what finished (a stopped channel's handle answers with an error: also done).
  void reap() {
    for (size_t i = 0; i < live.size();) {
      int on = 0;
      if (fm.playing(live[i].channel, &on) != 0 || !on) {
        fm.release(live[i].sound);
        live.erase(live.begin() + static_cast<long>(i));
      } else {
        ++i;
      }
    }
  }

  // Everything the game's sound engine has -> game_sound.txt; a summary for the log.
  std::string dump(const SPF_Sound_API* a) {
    if (!a || !a->SND_IsReady || !a->SND_IsReady()) return "SPF sound not ready";
    const std::string dir = out_dir();
    FILE* f = nullptr;
    if (dir.empty() || fopen_s(&f, (dir + "\\game_sound.txt").c_str(), "wb") || !f) return "cannot write game_sound.txt";
    char name[512];
    const int buses = a->SND_GetBusCount ? a->SND_GetBusCount() : 0;
    fprintf(f, "# buses: %d (path, volume, muted, paused)\n", buses);
    for (int i = 0; i < buses; ++i) {
      name[0] = 0; a->SND_GetBusPath(i, name, sizeof(name));
      fprintf(f, "bus %s %.3f %d %d\n", name, a->SND_GetBusVolume(i), a->SND_GetBusMute(i), a->SND_GetBusPause(i));
    }
    const int vcas = a->SND_GetVCACount ? a->SND_GetVCACount() : 0;
    fprintf(f, "# VCAs: %d\n", vcas);
    for (int i = 0; i < vcas; ++i) {
      name[0] = 0; a->SND_GetVCAPath(i, name, sizeof(name));
      fprintf(f, "vca %s %.3f\n", name, a->SND_GetVCAVolume(i));
    }
    const int params = a->SND_GetGlobalParamCount ? a->SND_GetGlobalParamCount() : 0;
    fprintf(f, "# global parameters: %d (name, value, min, max)\n", params);
    for (int i = 0; i < params; ++i) {
      name[0] = 0; a->SND_GetGlobalParamName(i, name, sizeof(name));
      float lo = 0, hi = 0; a->SND_GetGlobalParamRange(i, &lo, &hi);
      fprintf(f, "param %s %.3f %.3f %.3f\n", name, a->SND_GetGlobalParamValue(name), lo, hi);
    }
    const int banks = a->SND_GetBankCount ? a->SND_GetBankCount() : 0;
    fprintf(f, "# banks: %d\n", banks);
    for (int i = 0; i < banks; ++i) { name[0] = 0; a->SND_GetBankPath(i, name, sizeof(name)); fprintf(f, "bank %s\n", name); }
    const int events = a->SND_GetEventCount ? a->SND_GetEventCount() : 0;
    fprintf(f, "# events: %d (path, 3d, oneshot, stream, live instances, min/max distance)\n", events);
    int live_n = 0;
    for (int i = 0; i < events; ++i) {
      name[0] = 0; a->SND_GetEventPath(i, name, sizeof(name));
      const int k = a->SND_GetEventLiveInstanceCount ? a->SND_GetEventLiveInstanceCount(i) : 0;
      live_n += k > 0;
      fprintf(f, "event %s %d %d %d %d %.1f %.1f\n", name, a->SND_IsEvent3D(i), a->SND_IsEventOneshot(i),
              a->SND_IsEventStream(i), k, a->SND_GetEventMinDistance(i), a->SND_GetEventMaxDistance(i));
    }
    float lp[12] = {0};
    if (a->SND_GetListenerAttributes && a->SND_GetListenerAttributes(0, &lp[0], &lp[1], &lp[2], &lp[3], &lp[4], &lp[5],
                                                                     &lp[6], &lp[7], &lp[8], &lp[9], &lp[10], &lp[11]))
      fprintf(f, "# listener pos %.2f %.2f %.2f fwd %.3f %.3f %.3f up %.3f %.3f %.3f\n", lp[0], lp[1], lp[2], lp[6], lp[7],
              lp[8], lp[9], lp[10], lp[11]);
    fclose(f);
    return "buses " + std::to_string(buses) + ", VCAs " + std::to_string(vcas) + ", params " + std::to_string(params) +
           ", banks " + std::to_string(banks) + ", events " + std::to_string(events) + " (" + std::to_string(live_n) +
           " playing) -> game_sound.txt";
  }

  // Every global parameter's value, one line (for the window / head tests).
  std::string params_line(const SPF_Sound_API* a) {
    if (!a || !a->SND_IsReady || !a->SND_IsReady() || !a->SND_GetGlobalParamCount) return "not ready";
    std::string s;
    char name[128], buf[200];
    for (int i = 0, n = a->SND_GetGlobalParamCount(); i < n && i < 64; ++i) {
      name[0] = 0; a->SND_GetGlobalParamName(i, name, sizeof(name));
      std::snprintf(buf, sizeof(buf), "%s%s=%.2f", s.empty() ? "" : " ", name, a->SND_GetGlobalParamValue(name));
      s += buf;
    }
    return s;
  }
};

}  // namespace snd
