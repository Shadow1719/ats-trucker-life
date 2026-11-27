// 0.8.16: the shared-memory radio ring as companion/radio_ring.py writes it -> radio3d::Ring::read (no FMOD needed).
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <windows.h>
#include <SPF/SPF_API/SPF_Sound_API.h>
#include "../radio3d.hpp"

#define CHECK(c) do { if (!(c)) { std::printf("FAIL line %d: %s\n", __LINE__, #c); return 1; } } while (0)

int main() {
  const uint32_t cap = 4096, rate = 22050;
  HANDLE m = CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0, 64 + cap * 2, L"Local\\TruckerLifeRadioPCM");
  CHECK(m);
  auto* b = static_cast<uint8_t*>(MapViewOfFile(m, FILE_MAP_ALL_ACCESS, 0, 0, 0));
  CHECK(b);
  radio3d::Ring& r = radio3d::g_ring;
  CHECK(!r.open());                                       // no header yet: refused
  const uint32_t magic = 0x41524c54u, ver = 1;
  std::memcpy(b, &magic, 4); std::memcpy(b + 4, &ver, 4); std::memcpy(b + 8, &rate, 4); std::memcpy(b + 12, &cap, 4);
  CHECK(r.open() && r.rate == rate && r.cap == cap);
  auto* s = reinterpret_cast<int16_t*>(b + 64);
  for (uint32_t i = 0; i < 100; ++i) s[i] = static_cast<int16_t>(i + 1);
  uint64_t w = 100; std::memcpy(b + 16, &w, 8);
  int16_t out[150];
  radio3d::pcm_read(nullptr, out, sizeof(out));
  CHECK(out[0] == 1 && out[99] == 100 && out[100] == 0 && out[149] == 0);   // the rest is silence, never noise
  uint64_t rd = 0; std::memcpy(&rd, b + 24, 8);
  CHECK(rd == 100);
  for (uint32_t i = 0; i < cap; ++i) s[(100 + i) % cap] = 7;              // wrap around
  w = 100 + 3000; std::memcpy(b + 16, &w, 8);
  radio3d::pcm_read(nullptr, out, sizeof(out));
  CHECK(out[0] == 7 && out[149] == 7);
  w = 1000000; std::memcpy(b + 16, &w, 8);                                  // far ahead: jump to half a ring behind
  radio3d::pcm_read(nullptr, out, 20);
  std::memcpy(&rd, b + 24, 8);
  CHECK(rd == 1000000 - cap / 2 + 10);
  CHECK(sizeof(radio3d::ExInfo) == 224);                                   // FMOD 2.0x x64 FMOD_CREATESOUNDEXINFO
  r.close();
  std::printf("RADIO3D-TEST-OK\n");
  return 0;
}
