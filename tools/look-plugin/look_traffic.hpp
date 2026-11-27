// look_traffic.hpp: which AI vehicle flashes its high beams right now, read from the game (amtrucks.exe research,
// C:/ade/research/look/flash_ghidra.md; Ghidra only on the game's own executable). Included by look_more.hpp.
// The game: an AI vehicle that gives way flashes a "go ahead" - light bit 0x4 for 0.2 s, repeated - and the light
// mask of every AI vehicle is at *(veh+0x210)+0x1c0. The vehicles are in two lists of the traffic manager (a global).
// Per build (rule: the current game and the one before): the manager's RVA is found by a byte pattern whose rip
// displacement points at it; the table below gives the lists' offsets for that build. Another build: off, with a log
// line, and the white-out stays with the picture alone. Every read is guarded: a wrong pointer is a skipped frame.
// This is the TRIGGER; the picture still says WHERE (a light in view jumping) - a flash nobody sees whites nothing.

struct TrafficBuild { uint32_t mgr_rva, arr1, cnt1, arr2, cnt2; const char* name; };
const TrafficBuild kTrafficBuilds[] = {
  {0x36BADE0, 0x170, 0x178, 0x198, 0x1a0, "1.61.3.18"},
  {0x3719CF8, 0x178, 0x180, 0x1a0, 0x1a8, "1.62.1.1"},
};
struct Traffic {
  bool scanned = false, ok = false, told = false;
  uintptr_t base = 0, mgr_global = 0;
  const TrafficBuild* b = nullptr;
  std::vector<std::pair<uintptr_t, bool>> prev;      // vehicle -> its high-beam bit last frame
  long events = 0, frames = 0;
} g_traffic;
std::atomic<double> g_mem_flash_t{-100.0};
std::atomic<float> g_mem_flash_dist{0};

bool rd(const void* p, void* out, size_t n) {
  __try { std::memcpy(out, p, n); return true; }
  __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}
template <class T> bool rdv(uintptr_t a, T& v) { return a > 0x10000 && rd(reinterpret_cast<const void*>(a), &v, sizeof v); }

// "BA 04 00 00 00 48 8B 88 ?? ?? ?? ?? 48 8B 01 FF 90 88 00 00 00 48 8B 05 ?? ?? ?? ??" - the flash's light-off, then
// the traffic manager loaded rip-relative
uintptr_t scan_manager(uintptr_t base, size_t size) {
  static const int pat[] = {0xBA, 0x04, 0x00, 0x00, 0x00, 0x48, 0x8B, 0x88, -1, -1, -1, -1, 0x48, 0x8B, 0x01, 0xFF, 0x90, 0x88, 0x00, 0x00, 0x00, 0x48, 0x8B, 0x05};
  const int n = sizeof pat / sizeof pat[0];
  const uint8_t* p = reinterpret_cast<const uint8_t*>(base);
  for (size_t i = 0; i + n + 4 < size; ++i) {
    if (p[i] != 0xBA) continue;
    int k = 1;
    for (; k < n; ++k) if (pat[k] >= 0 && p[i + k] != pat[k]) break;
    if (k < n) continue;
    int32_t disp = 0;
    std::memcpy(&disp, p + i + n, 4);
    return base + i + n + 4 + disp;                  // rip after the mov's displacement
  }
  return 0;
}
bool scan_guarded(uintptr_t base, size_t size, uintptr_t& out) {
  __try { out = scan_manager(base, size); return true; }
  __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}

void traffic_find() {
  Traffic& T = g_traffic;
  T.scanned = true;
  HMODULE m = GetModuleHandleA(nullptr);
  const auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(m);
  const auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS*>(reinterpret_cast<const uint8_t*>(m) + dos->e_lfanew);
  T.base = reinterpret_cast<uintptr_t>(m);
  const IMAGE_SECTION_HEADER* sec = IMAGE_FIRST_SECTION(nt);
  uintptr_t g = 0;
  for (int i = 0; i < nt->FileHeader.NumberOfSections && !g; ++i)
    if (sec[i].Characteristics & IMAGE_SCN_MEM_EXECUTE) scan_guarded(T.base + sec[i].VirtualAddress, sec[i].Misc.VirtualSize, g);
  if (!g) { log_line("look", "traffic: the game's flash code was not found in this build: the white-out follows the picture alone"); return; }
  const uint32_t rva = (uint32_t)(g - T.base);
  for (const auto& b : kTrafficBuilds) if (b.mgr_rva == rva) T.b = &b;
  if (!T.b) { log_line("look", "traffic: manager at RVA " + std::to_string(rva) + " is not in our table (only 1.61.3.18 and 1.62.1.1): the white-out follows the picture alone"); return; }
  T.mgr_global = g;
  T.ok = true;
  log_line("look", std::string("traffic: the AI flash is read from the game (build ") + T.b->name + ")");
}

// once per OnUpdate: a rising high-beam bit on an AI vehicle near the camera = a flash now
void traffic_tick(const Feed& f, double now) {
  Traffic& T = g_traffic;
  if (!T.scanned) traffic_find();
  if (!T.ok || !f.cam) return;
  uintptr_t mgr = 0;
  if (!rdv(T.mgr_global, mgr) || !mgr) return;
  std::vector<std::pair<uintptr_t, bool>> cur;
  int seen = 0;
  for (int list = 0; list < 2; ++list) {
    uintptr_t data = 0; uint32_t cnt = 0;
    if (!rdv(mgr + (list ? T.b->arr2 : T.b->arr1), data) || !rdv(mgr + (list ? T.b->cnt2 : T.b->cnt1), cnt) || !data || cnt > 1024) continue;
    for (uint32_t i = 0; i < cnt; ++i) {
      uintptr_t veh = 0, ctrl = 0; uint32_t mask = 0;
      if (!rdv(data + i * 8, veh) || !veh || !rdv(veh + 0x210, ctrl) || !ctrl || !rdv(ctrl + 0x1c0, mask)) continue;
      ++seen;
      const bool hb = (mask & 4) != 0;
      bool was = false;
      for (const auto& pv : T.prev) if (pv.first == veh) { was = pv.second; break; }
      if (hb && !was) {
        float x = 0, y = 0, z = 0; int16_t sx = 0, sz = 0;
        if (rdv(veh + 0x28, x) && rdv(veh + 0x2c, y) && rdv(veh + 0x30, z) && rdv(veh + 0x34, sx) && rdv(veh + 0x36, sz)) {
          const double wx = x + sx * 512.0, wz = z + sz * 512.0;
          const double dx = wx - f.pos[0], dy = y - f.pos[1], dz = wz - f.pos[2];
          const float dist = (float)std::sqrt(dx * dx + dy * dy + dz * dz);
          if (++T.events <= 30) log_line("look", "traffic: an AI vehicle flashes its high beams, " + std::to_string((int)dist) + " m away");
          if (dist < 180) { g_mem_flash_t = now; g_mem_flash_dist = dist; }
        }
      }
      cur.emplace_back(veh, hb);
    }
  }
  T.prev.swap(cur);
  if (++T.frames == 600 && !T.told) { T.told = true; log_line("look", "traffic: " + std::to_string(seen) + " AI vehicles in the lists"); }
}
