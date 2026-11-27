// The block the Trucker Life app writes for its ReShade add-on (companion/reshade_link.py writes the same layout:
// little endian, 64 bytes, once a second). Shared by the add-on and by link_check.exe (the cross-language check).
#pragma once

#include <windows.h>

#include <cmath>
#include <cstdint>
#include <cstring>

namespace tlblock {
constexpr wchar_t NAME[] = L"Local\\TruckerLife_ReShade_v1";
constexpr uint32_t MAGIC = 0x53524C54;   // "TLRS"
constexpr uint64_t STALE_MS = 5000;      // no write for 5 s = the app is gone

struct Block {
  uint32_t magic, version, seq, flags;   // flags bit 0 = the fatigue look on, bit 1 = the live light on (version 2)
  float fatigue, strength, blur, desat;  // 0..1: how tired, the player's intensity, the share of each look
  uint64_t beat_ms;                      // the app's GetTickCount64() at the last write
  float exposure, contrast, sat, warmth, haze;   // 2026-10-31, version 2: the live light (TL_LiveLight.fx)
  uint8_t pad[4];
};
constexpr int NVALUES = 8;               // what targets() gives: fatigue, blur, desat, exposure, contrast, sat, warmth, haze
static_assert(sizeof(Block) == 64, "the app writes 64 bytes");

class Reader {
 public:
  ~Reader() { close(); }

  // what the effects should show now: [0] fatigue x strength, [1] blur share, [2] colour share, [3..7] the live light
  // (exposure EV, contrast, saturation, warmth, haze) - all 0 when the app is not there, that part is switched off or
  // the block is stale
  void targets(float out[NVALUES]) {
    for (int i = 0; i < NVALUES; ++i) out[i] = 0.0f;
    const Block* b = open();
    if (!b) return;
    Block c;
    std::memcpy(&c, b, sizeof(c));       // one copy; a torn read lasts one frame and is eased anyway
    if (c.magic != MAGIC || (c.version != 1 && c.version != 2)) return;
    const uint64_t age = GetTickCount64() - c.beat_ms;
    if (age > STALE_MS) {
      if (age > 60000) close();          // the app closed long ago: open it again when it is back
      return;
    }
    if (c.flags & 1) {
      out[0] = unit(c.fatigue) * unit(c.strength);
      out[1] = unit(c.blur);
      out[2] = unit(c.desat);
    }
    if (c.version >= 2 && (c.flags & 2)) {
      out[3] = clampf(c.exposure, -2.0f, 1.0f);
      out[4] = clampf(c.contrast, -0.5f, 0.5f);
      out[5] = clampf(c.sat, -0.8f, 0.5f);
      out[6] = clampf(c.warmth, -1.0f, 1.0f);
      out[7] = clampf(c.haze, 0.0f, 1.0f);
    }
  }

  bool is_open() const { return view_ != nullptr; }

  void close() {
    if (view_) UnmapViewOfFile(view_);
    if (map_) CloseHandle(map_);
    view_ = nullptr;
    map_ = nullptr;
  }

 private:
  static float unit(float v) { return std::isfinite(v) ? (v < 0 ? 0.0f : v > 1 ? 1.0f : v) : 0.0f; }
  static float clampf(float v, float lo, float hi) { return std::isfinite(v) ? (v < lo ? lo : v > hi ? hi : v) : 0.0f; }

  const Block* open() {
    if (view_) return view_;
    const uint64_t now = GetTickCount64();
    if (now < next_try_) return nullptr;
    next_try_ = now + 2000;              // the app may start later: look again every 2 s, cheaply
    map_ = OpenFileMappingW(FILE_MAP_READ, FALSE, NAME);
    if (!map_) return nullptr;
    view_ = static_cast<const Block*>(MapViewOfFile(map_, FILE_MAP_READ, 0, 0, sizeof(Block)));
    if (!view_) close();
    return view_;
  }

  HANDLE map_ = nullptr;
  const Block* view_ = nullptr;
  uint64_t next_try_ = 0;
};
}  // namespace tlblock
