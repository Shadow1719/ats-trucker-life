// 0.9.39: the map pieces the game holds, live (the maintainer 2026-11-01: "map the game's pieces - map mods reuse them";
// the core reading what is loaded works on any map, any mod). Research, read only: commands for a test.
//
// Ghidra on SCS's own amtrucks.exe 1.61.3.18 (docs/research/ghidra_world_1.61.3_2026-11-01.md):
//   the sector manager    *(exe + 0x3051d00)         (FUN_140c1e700 / FUN_140c67c60 pass it to the sector calls)
//     sectors             +0x18 (pointer array), +0x20 (count)   (FUN_140451a10 walks them for "Sector %d,%d not found")
//   a sector              +0x24 / +0x28 its index x / z; items: +0x60 / +0x68 and +0xb0 / +0xb8 (two pointer arrays)
//   the sector size (m)   *(int*)(exe + 0x2d60204)   (FUN_140445ae0: the sector's box = index * size)
//   an item               +0x0a type (the map format's ids: 4 prefab, 5 model, 34 trigger, 40 compound ...),
//                         +0x0c / +0x14 the box's min x / z, +0x20 / +0x28 its max x / z (metres), +0x40 its uid
// Which piece an item is (0.9.40, decoded in game 2026-11-01 by matching the dumped uids with the 1.61 map data):
//   a prefab (type 4)     +0x98 -> its descriptor; descriptor +0x38 -> the model path ("/prefab/.../x.pmd")
//   a model (type 5)      +0x50 -> its descriptor; descriptor +0x58 -> the model path ("/model/.../x.pmd")
//   a compound (type 40)  +0x68 the child count, +0x78 the children (inline pointers, at most 16): model items,
//                         laid out like type 5 (the station shops are compounds)
//
//   WORLD info          - the manager, the sector count and size, the items in the truck's sector
//   WORLD near <m>      - the items within <m> metres of the truck (type, uid, centre), the nearest dumped
// Everything is checked before use (another game version = "layout not recognised", nothing read further).
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <sstream>
#include <string>
#include <vector>

namespace world {

constexpr uintptr_t kManager = 0x3051d00, kSectorSize = 0x2d60204;
constexpr uintptr_t kSectors = 0x18, kSectorCount = 0x20, kSecX = 0x24, kSecZ = 0x28;
constexpr uintptr_t kLists[2][2] = {{0x60, 0x68}, {0xb0, 0xb8}};
constexpr uintptr_t kType = 0x0a, kMinX = 0x0c, kMinZ = 0x14, kMaxX = 0x20, kMaxZ = 0x28, kUid = 0x40;
constexpr uintptr_t kPrefabDesc = 0x98, kPrefabPath = 0x38, kModelDesc = 0x50, kModelPath = 0x58;
constexpr uintptr_t kKids = 0x68, kKid0 = 0x78;
constexpr size_t kMaxKids = 16;

struct Item { uintptr_t at = 0; int type = 0; unsigned long long uid = 0; float x = 0, z = 0, d = 0; };

struct Map {
  uintptr_t mgr = 0, sectors = 0;
  size_t count = 0;
  int size = 0;
  std::string why;
};

inline uintptr_t exe_base() { return reinterpret_cast<uintptr_t>(GetModuleHandleW(nullptr)); }

inline bool open(Map* m) {
  const uintptr_t base = exe_base();
  if (!base) { m->why = "no exe base"; return false; }
  if (!read_mem(base + kManager, &m->mgr, 8) || !m->mgr) { m->why = "no sector manager (not in the world yet?)"; return false; }
  if (!read_mem(base + kSectorSize, &m->size, 4) || m->size < 100 || m->size > 20000) {
    m->why = "layout not recognised (sector size " + std::to_string(m->size) + ")"; return false;
  }
  if (!read_mem(m->mgr + kSectors, &m->sectors, 8) || !read_mem(m->mgr + kSectorCount, &m->count, 8) ||
      !m->sectors || m->count == 0 || m->count > 200000) {
    m->why = "layout not recognised (sector count " + std::to_string(m->count) + ")"; return false;
  }
  return true;
}

inline bool sector_index(uintptr_t sec, int* x, int* z) {
  return read_mem(sec + kSecX, x, 4) && read_mem(sec + kSecZ, z, 4) && std::abs(*x) < 100000 && std::abs(*z) < 100000;
}

inline bool read_item(uintptr_t at, Item* it) {
  unsigned char type = 0; float b[4];
  if (!read_mem(at + kType, &type, 1) || !read_mem(at + kMinX, &b[0], 4) || !read_mem(at + kMinZ, &b[1], 4) ||
      !read_mem(at + kMaxX, &b[2], 4) || !read_mem(at + kMaxZ, &b[3], 4) || !read_mem(at + kUid, &it->uid, 8)) return false;
  for (float f : b) if (!std::isfinite(f) || std::fabs(f) > 1.0e7f) return false;
  it->at = at; it->type = type; it->x = 0.5f * (b[0] + b[2]); it->z = 0.5f * (b[1] + b[3]);
  return true;
}

// the items of every sector whose box comes within r of (x, z)
inline std::vector<Item> items_near(const Map& m, double x, double z, double r, size_t* n_sec) {
  std::vector<Item> out;
  const int sx0 = static_cast<int>(std::floor((x - r) / m.size)), sx1 = static_cast<int>(std::floor((x + r) / m.size));
  const int sz0 = static_cast<int>(std::floor((z - r) / m.size)), sz1 = static_cast<int>(std::floor((z + r) / m.size));
  *n_sec = 0;
  for (size_t i = 0; i < m.count; ++i) {
    uintptr_t sec = 0; int ix = 0, iz = 0;
    if (!read_mem(m.sectors + 8 * i, &sec, 8) || !sec || !sector_index(sec, &ix, &iz)) continue;
    if (ix < sx0 || ix > sx1 || iz < sz0 || iz > sz1) continue;
    ++*n_sec;
    for (const auto& l : kLists) {
      uintptr_t arr = 0; size_t n = 0;
      if (!read_mem(sec + l[0], &arr, 8) || !read_mem(sec + l[1], &n, 8) || !arr || n > 500000) continue;
      for (size_t k = 0; k < n; ++k) {
        uintptr_t at = 0; Item it;
        if (!read_mem(arr + 8 * k, &at, 8) || !at || !read_item(at, &it)) continue;
        it.d = static_cast<float>(std::hypot(it.x - x, it.z - z));
        if (it.d <= r) out.push_back(it);
      }
    }
  }
  std::sort(out.begin(), out.end(), [](const Item& a, const Item& b) { return a.d < b.d; });
  return out;
}

// the model path of a prefab / model item ("" when not one or unreadable): printable ASCII only, at most 200 chars
inline std::string piece_path(uintptr_t at, int type) {
  if (type != 4 && type != 5) return "";
  uintptr_t desc = 0, str = 0;
  if (!read_mem(at + (type == 4 ? kPrefabDesc : kModelDesc), &desc, 8) || !desc ||
      !read_mem(desc + (type == 4 ? kPrefabPath : kModelPath), &str, 8) || !str) return "";
  char b[201] = {0};
  for (size_t i = 0; i < 200; ++i) {
    if (!read_mem(str + i, &b[i], 1)) return "";
    if (!b[i]) break;
    if (b[i] < 32 || b[i] > 126 || b[i] == '"' || b[i] == '\\') return "";
  }
  return std::string(b);
}

// a compound's children (model items): their paths and centres
inline std::vector<Item> kids(uintptr_t at) {
  std::vector<Item> out;
  size_t n = 0;
  if (!read_mem(at + kKids, &n, 8) || n == 0 || n > kMaxKids) return out;
  for (size_t k = 0; k < n; ++k) {
    uintptr_t c = 0; Item it;
    if (read_mem(at + kKid0 + 8 * k, &c, 8) && c && read_item(c, &it)) out.push_back(it);
  }
  return out;
}

inline std::string hex(uintptr_t at, size_t n) {
  std::string s;
  for (size_t i = 0; i < n; i += 8) {
    unsigned long long q = 0;
    if (!read_mem(at + i, &q, 8)) { s += " ????????????????"; continue; }
    char w[24]; std::snprintf(w, sizeof w, " %016llx", q); s += w;
  }
  return s;
}

inline void handle(const std::string& args) {           // network thread (read only)
  std::istringstream in(args);
  std::string cmd; double r = 150;
  in >> cmd;
  if (cmd != "info" && cmd != "near") { log_line("world", "usage: WORLD info | near <metres>"); return; }
  if (cmd == "near" && (!(in >> r) || !std::isfinite(r))) r = 150;
  r = (std::max)(5.0, (std::min)(2000.0, r));
  Map m;
  if (!open(&m)) {
    log_line("world", "refused: " + m.why);
    snapshot_and_queue("world_result", "{\"ok\":false,\"why\":\"" + m.why + "\"}");
    return;
  }
  double x = 0, z = 0;
  { std::lock_guard<std::mutex> lk(g_state_mutex);
    x = g_state.truck_data.world_placement.position.x; z = g_state.truck_data.world_placement.position.z; }
  size_t n_sec = 0;
  const auto items = items_near(m, x, z, cmd == "info" ? m.size : r, &n_sec);
  int types[64] = {0};
  for (const auto& it : items) if (it.type >= 0 && it.type < 64) ++types[it.type];
  std::ostringstream o; o.setf(std::ios::fixed); o.precision(1);
  o << "{\"ok\":true,\"sectors\":" << m.count << ",\"size\":" << m.size << ",\"read\":" << n_sec
    << ",\"truck\":[" << x << "," << z << "],\"r\":" << r << ",\"items\":" << items.size() << ",\"types\":{";
  bool first = true;
  for (int t = 0; t < 64; ++t) if (types[t]) { o << (first ? "" : ",") << "\"" << t << "\":" << types[t]; first = false; }
  o << "},\"near\":[";
  for (size_t i = 0; i < items.size() && i < 40; ++i) {
    char u[24]; std::snprintf(u, sizeof u, "%016llx", items[i].uid);
    o << (i ? "," : "") << "[" << items[i].type << ",\"" << u << "\"," << items[i].x << "," << items[i].z;
    if (items[i].type == 4 || items[i].type == 5) o << ",\"" << piece_path(items[i].at, items[i].type) << "\"";
    if (items[i].type == 40) {                          // 0.9.40: [path, x, z] per child model
      o << ",[";
      const auto ks = kids(items[i].at);
      for (size_t k = 0; k < ks.size(); ++k)
        o << (k ? "," : "") << "[\"" << piece_path(ks[k].at, 5) << "\"," << ks[k].x << "," << ks[k].z << "]";
      o << "]";
    }
    o << "]";
  }
  o << "]}";
  log_line("world", cmd + " " + o.str());
  snapshot_and_queue("world_result", o.str());
  if (cmd == "near") {                                  // the bytes of the nearest prefabs / models, to decode them
    int dumped[64] = {0};
    for (const auto& it : items) {
      if ((it.type != 4 && it.type != 5 && it.type != 40) || dumped[it.type] >= 4) continue;
      ++dumped[it.type];
      char u[24]; std::snprintf(u, sizeof u, "%016llx", it.uid);
      log_line("world", "dump type " + std::to_string(it.type) + " uid " + u + " d " + std::to_string(static_cast<int>(it.d)) +
                        " m:" + hex(it.at, 0x100));
    }
  }
}

}  // namespace world
