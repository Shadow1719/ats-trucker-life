// 0.8.16: the app's local radio through the game's own sound (the maintainer: "it still does not sound dimensional - it is
// the plain vanilla sound"). The app decodes the station and wears it down by the signal as before (radio_player.py),
// then writes the 16-bit mono PCM into a shared-memory ring ("Local\TruckerLifeRadioPCM"); here an FMOD user stream on
// the game's FMOD core system reads that ring and plays it as a 3D sound from the dashboard speaker: the cab speaker
// stays in the dash when the head turns, and the game's master volume applies.
//
// Ring layout (little endian, written by companion/radio_ring.py):
//   0 u32 magic 'TLRA'   4 u32 version 1   8 u32 rate   12 u32 capacity (samples)
//   16 u64 written (samples, app)   24 u64 read (samples, here)   32 u64 app heartbeat (ms)   40.. reserved
//   64 int16 samples[capacity]
// One writer (the app), one reader (FMOD's stream thread here). An empty ring plays silence.
//
// Commands (network thread -> game thread): RADIO3D on <x right> <y up> <z forward> <gain> | RADIO3D off.
// The position is cab-fixed (metres from the driver's head looking ahead); every frame it is turned into head space
// with the interior camera's head yaw / pitch. Plays only - nothing of the game's is changed (also fine in MP).
#pragma once
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>
#ifdef _WIN32
#include <windows.h>
#endif
#include "sound_test.hpp"

namespace radio3d {

constexpr unsigned kOpenUser = 0x8, kLoopNormal = 0x2, k3D = 0x10, kCreateStream = 0x80, kHeadRelative = 0x40000;
constexpr int kPcm16 = 2;
constexpr size_t kHeader = 64;

// FMOD 2.0x FMOD_CREATESOUNDEXINFO (fmod_common.h); cbsize = sizeof - FMOD rejects a wrong size, then we log it.
struct ExInfo {
  int cbsize; unsigned length, fileoffset; int numchannels, defaultfrequency, format; unsigned decodebuffersize;
  int initialsubsound, numsubsounds; int* inclusionlist; int inclusionlistnum;
  void* pcmreadcallback; void* pcmsetposcallback; void* nonblockcallback; const char* dlsname; const char* encryptionkey;
  int maxpolyphony; void* userdata; int suggestedsoundtype;
  void *fileuseropen, *fileuserclose, *fileuserread, *fileuserseek, *fileuserasyncread, *fileuserasynccancel, *fileuserdata;
  int filebuffersize, channelorder; void* initialsoundgroup; unsigned initialseekposition; int initialseekpostype;
  int ignoresetfilesystem; unsigned audioqueuepolicy, minmidigranularity; int nonblockthreadid; void* fsbguid;
};

struct Ring {
  uint8_t* base = nullptr;
  uint32_t rate = 0, cap = 0;
#ifdef _WIN32
  HANDLE map = nullptr;
#endif
  bool open() {
#ifdef _WIN32
    if (base) return true;
    map = OpenFileMappingW(FILE_MAP_READ | FILE_MAP_WRITE, FALSE, L"Local\\TruckerLifeRadioPCM");
    if (!map) return false;
    base = static_cast<uint8_t*>(MapViewOfFile(map, FILE_MAP_READ | FILE_MAP_WRITE, 0, 0, 0));
    if (!base) { CloseHandle(map); map = nullptr; return false; }
    uint32_t magic = 0, ver = 0;
    std::memcpy(&magic, base, 4); std::memcpy(&ver, base + 4, 4);
    std::memcpy(&rate, base + 8, 4); std::memcpy(&cap, base + 12, 4);
    if (magic != 0x41524c54u || ver != 1 || rate < 8000 || rate > 48000 || cap < 1024 || cap > (1u << 22)) { close(); return false; }
    return true;
#else
    return false;
#endif
  }
  void close() {
#ifdef _WIN32
    if (base) UnmapViewOfFile(base);
    if (map) CloseHandle(map);
    base = nullptr; map = nullptr;
#endif
  }
  volatile uint64_t* written() const { return reinterpret_cast<volatile uint64_t*>(base + 16); }
  volatile uint64_t* readpos() const { return reinterpret_cast<volatile uint64_t*>(base + 24); }
  // FMOD's stream thread: copy what is there, silence for the rest (an underrun is a short gap, never noise).
  void read(int16_t* out, size_t n) {
    if (!base) { std::memset(out, 0, n * 2); return; }
    uint64_t w = *written(), r = *readpos();
    if (w < r || w - r > cap) r = w > cap / 2 ? w - cap / 2 : 0;       // the app restarted / we fell far behind
    const size_t have = static_cast<size_t>((std::min)(static_cast<uint64_t>(n), w - r));
    const int16_t* s = reinterpret_cast<const int16_t*>(base + kHeader);
    for (size_t i = 0; i < have; ++i) out[i] = s[(r + i) % cap];
    if (have < n) std::memset(out + have, 0, (n - have) * 2);
    *readpos() = r + have;
  }
};

inline Ring g_ring;

inline int __stdcall pcm_read(void*, void* data, unsigned bytes) {
  g_ring.read(static_cast<int16_t*>(data), bytes / 2);
  return 0;
}

// 0.8.20: a looping 2 s sample made from a silent WAV file (no FMOD_CREATESOUNDEXINFO at all - FMOD 2.03.11 in game
// refused every user stream with 31 whatever its size), filled from the ring with Sound::lock just ahead of where the
// channel plays. The same createSound call as the probe's 3D test beep, which works in game.
// 0.8.21: "no loop file" in game - a fixed name in the app's folder could not be written. Now a name of its own per
// try, the app's folder first and the Windows temp folder next; the reason is logged when both fail.
inline std::string silence_wav(uint32_t rate, uint32_t samples, std::string& why) {
  static int n = 0;
  ++n;
  std::vector<std::string> dirs;
  const std::string dir = snd::out_dir();
  if (!dir.empty()) dirs.push_back(dir);
#ifdef _WIN32
  char tmp[MAX_PATH] = {0};
  DWORD k = GetTempPathA(MAX_PATH, tmp);
  if (k && k < MAX_PATH) dirs.push_back(std::string(tmp, k));
#endif
  FILE* f = nullptr;
  std::string path;
  for (const auto& d : dirs) {
    const bool slash = !d.empty() && (d.back() == '\\' || d.back() == '/');
    path = d + (slash ? "" : "\\") + "tl_radio3d_" + std::to_string(GetCurrentProcessId()) + "_" + std::to_string(n) + ".wav";
    const errno_t e = fopen_s(&f, path.c_str(), "wb");
    if (!e && f) break;
    why += (why.empty() ? "" : "; ") + path + ": errno " + std::to_string((int)e);
    f = nullptr;
  }
  if (!f) return {};
  auto u32 = [&](uint32_t v) { fwrite(&v, 4, 1, f); };
  auto u16 = [&](uint16_t v) { fwrite(&v, 2, 1, f); };
  const uint32_t bytes = samples * 2;
  fwrite("RIFF", 1, 4, f); u32(36 + bytes); fwrite("WAVEfmt ", 1, 8, f);
  u32(16); u16(1); u16(1); u32(rate); u32(rate * 2); u16(2); u16(16);
  fwrite("data", 1, 4, f); u32(bytes);
  std::vector<int16_t> zero(samples, 0);
  fwrite(zero.data(), 2, zero.size(), f);
  fclose(f);
  return path;
}

struct Player {
  bool want = false;
  float x = 0.45f, y = -0.30f, z = 0.70f, gain = 1.0f;     // the dash speaker, from the head looking ahead
  // 0.8.45 (the maintainer: "the radio sounds the same from outside the cab"): with any camera but the interior one the
  // listener is not in the seat - the caller puts the dash speaker where it really is from the camera (out_r right,
  // out_u up, out_f forward, metres) and the closed cab takes most of the sound (OUTSIDE_GAIN), FMOD lowers it with
  // the distance on top (full within 3 m, then 3 / d)
  bool outside = false;
  float out_r = 0, out_u = 0, out_f = 3.0f;
  // 2026-11-09 (the maintainer: "radio se aude la fel ca din cab si de afara. not ok"): a closed cab - much quieter and
  // muffled (FMOD's low-pass on the channel) outside; 0.25 with no muffling sounded like the cab
  static constexpr float OUTSIDE_GAIN = 0.10f, OUTSIDE_LOWPASS = 0.12f;
  float eff_gain() const { return outside ? gain * OUTSIDE_GAIN : gain; }
  void* sound = nullptr; void* channel = nullptr;
  std::string status = "off";
  double next_try = 0;
  using Stop = int (*)(void*);
  using Lock = int (*)(void*, unsigned, unsigned, void**, void**, unsigned*, unsigned*);
  using Unlock = int (*)(void*, void*, void*, unsigned, unsigned);
  using GetPos = int (*)(void*, unsigned*, unsigned);
  Stop stop_fn = nullptr; Lock lock_fn = nullptr; Unlock unlock_fn = nullptr; GetPos pos_fn = nullptr;
  using LowPass = int (*)(void*, float);
  LowPass lp_fn = nullptr;
  uint32_t len = 0;                    // samples in the loop
  uint64_t played = 0, written = 0;    // samples, counted past the loop's wraps
  unsigned last_pos = 0;
  uint64_t silent_to = 0;              // the loop is silent from written up to here
  std::vector<int16_t> chunk;

  void off(snd::Tester& t) {
    if (channel && stop_fn) stop_fn(channel);
    if (sound && t.fm.release) t.fm.release(sound);
    channel = sound = nullptr;
    g_ring.close();
  }

  // samples [from, to) of the stream into the loop (from the ring, or silence)
  void fill(uint64_t from, uint64_t to, bool silent) {
    while (from < to) {
      const uint32_t at = static_cast<uint32_t>(from % len);
      const uint32_t n = static_cast<uint32_t>((std::min)(to - from, static_cast<uint64_t>(len - at)));
      chunk.resize(n);
      if (silent) std::memset(chunk.data(), 0, n * 2); else g_ring.read(chunk.data(), n);
      void *p1 = nullptr, *p2 = nullptr; unsigned l1 = 0, l2 = 0;
      if (lock_fn(sound, at * 2, n * 2, &p1, &p2, &l1, &l2) != 0) return;
      if (p1) std::memcpy(p1, chunk.data(), (std::min)(l1, n * 2));
      if (p2 && l1 < n * 2) std::memcpy(p2, reinterpret_cast<const char*>(chunk.data()) + l1, (std::min)(l2, n * 2 - l1));
      unlock_fn(sound, p1, p2, l1, l2);
      from += n;
    }
  }

  // game thread, every frame. yaw / pitch = the interior head rotation (radians, + yaw = right), interior = the cab cam.
  // Returns a line to log when the state changed.
  std::string frame(snd::Tester& t, const SPF_Sound_API* a, bool interior, float yaw, float pitch, double now) {
    if (!want) {
      if (sound) { off(t); status = "off"; return "radio3d off"; }
      return {};
    }
    if (!sound) {
      if (now < next_try) return {};
      next_try = now + 3.0;
      std::string why;
      void* sys = t.core(a, why);
      if (!sys) { status = "waiting: " + why; return {}; }
#ifdef _WIN32
      if (!stop_fn || !lock_fn || !unlock_fn || !pos_fn) {
        HMODULE core = GetModuleHandleW(L"fmod.dll");
        if (core) {
          stop_fn = reinterpret_cast<Stop>(GetProcAddress(core, "FMOD_Channel_Stop"));
          lock_fn = reinterpret_cast<Lock>(GetProcAddress(core, "FMOD_Sound_Lock"));
          unlock_fn = reinterpret_cast<Unlock>(GetProcAddress(core, "FMOD_Sound_Unlock"));
          pos_fn = reinterpret_cast<GetPos>(GetProcAddress(core, "FMOD_Channel_GetPosition"));
          lp_fn = reinterpret_cast<LowPass>(GetProcAddress(core, "FMOD_Channel_SetLowPassGain"));
        }
      }
#endif
      if (!lock_fn || !unlock_fn || !pos_fn) { status = "no FMOD lock / position"; next_try = now + 60.0; return "radio3d: " + status; }
      if (!g_ring.open()) { status = "waiting: no audio from the app yet"; return {}; }
      len = g_ring.rate * 2;
      std::string fwhy;
      const std::string path = silence_wav(g_ring.rate, len, fwhy);
      if (path.empty()) { g_ring.close(); status = "no loop file (" + fwhy + ")"; next_try = now + 60.0; return "radio3d: " + status; }
      int rc = t.fm.create(sys, path.c_str(), kLoopNormal | k3D | snd::kCreateSample | kHeadRelative, nullptr, &sound);
#ifdef _WIN32
      DeleteFileA(path.c_str());                             // a sample is loaded whole: the file is not needed after
#endif
      if (rc != 0 || !sound) {
        sound = nullptr; g_ring.close();
        status = "createSound rc=" + std::to_string(rc);
        next_try = now + 60.0;
        return "radio3d: " + status + " (the app plays it itself)";
      }
      played = 0; last_pos = 0; silent_to = 0;
      written = g_ring.rate / 4;                              // a quarter second of silence first, then the ring
      void* ch = nullptr;
      if (t.fm.play(sys, sound, nullptr, 1, &ch) != 0 || !ch) { off(t); status = "playSound failed"; return "radio3d: " + status; }
      channel = ch;
      // 0.8.22 (the maintainer: very quiet even at 200 %): FMOD lowers a 3D sound past its min distance - 0.3 m put the dash
      // speaker (~0.9 m away) at a third. Inside the cab nothing is lowered by distance; the direction stays.
      t.fm.minmax(ch, 3.0f, 50.0f);
      t.fm.vol(ch, eff_gain());
      place(t, interior, yaw, pitch);
      t.fm.paused(ch, 0);
      status = "playing";
      return "radio3d: playing from the dash (" + std::to_string(g_ring.rate) + " Hz, sample loop)";
    }
    int on = 0;
    if (t.fm.playing(channel, &on) != 0 || !on) { off(t); status = "stopped by the game"; next_try = now + 2.0; return "radio3d: channel stopped, restarting"; }
    unsigned pos = 0;
    if (pos_fn(channel, &pos, 2 /* FMOD_TIMEUNIT_PCM */) == 0 && pos < len) {
      played += pos >= last_pos ? pos - last_pos : len - last_pos + pos;
      last_pos = pos;
    }
    const uint64_t ahead = g_ring.rate / 4;
    if (written < played) written = played;                 // frames stopped (loading): start again from here
    if (written < played + ahead) {
      fill(written, played + ahead, false);
      written = played + ahead;
      // 0.8.22 (the maintainer: in the main menu the last 1-2 s looped): everything after what is written is silence, so
      // when the game stops calling us (menu, loading) the loop plays silence instead of repeating itself
      const uint64_t end = played + len - 1;
      if (silent_to < written) silent_to = written;
      if (silent_to < end) { fill(silent_to, end, true); silent_to = end; }
    }
    t.fm.vol(channel, eff_gain());
    if (lp_fn) lp_fn(channel, outside ? OUTSIDE_LOWPASS : 1.0f);
    place(t, interior, yaw, pitch);
    return {};
  }

  // The cab-fixed speaker in head space: turn by -yaw, -pitch. The game's FMOD is mirrored on X (sound_test.hpp).
  void place(snd::Tester& t, bool interior, float yaw, float pitch) {
    float px = x, py = y, pz = z;
    if (outside) { px = out_r; py = out_u; pz = out_f; }
    else if (interior) {
      const float cy = std::cos(yaw), sy = std::sin(yaw);
      const float x1 = px * cy - pz * sy, z1 = px * sy + pz * cy;
      const float cp = std::cos(pitch), sp = std::sin(pitch);
      const float y2 = py * cp - z1 * sp, z2 = py * sp + z1 * cp;
      px = x1; py = y2; pz = z2;
    }
    const float pos[3] = {-px, py, pz}, vel[3] = {0, 0, 0};
    t.fm.set3d(channel, pos, vel);
  }
};

}  // namespace radio3d
