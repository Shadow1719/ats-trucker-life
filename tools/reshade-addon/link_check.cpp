// link_check.exe: reads the block the Trucker Life app writes, the way the add-on does (tl_block.hpp), and prints
// what the effect would get - the cross-language check of the layout without ReShade or the game.
// Usage: link_check [seconds]   (prints once, or once a second for that long)
#include <cstdio>
#include <cstdlib>

#include "tl_block.hpp"

int main(int argc, char** argv) {
  const int secs = argc > 1 ? std::atoi(argv[1]) : 0;
  tlblock::Reader r;
  for (int i = 0; i <= secs; ++i) {
    float t[tlblock::NVALUES];
    r.targets(t);
    std::printf("open=%d fatigue=%.3f blur=%.3f desat=%.3f exposure=%.3f contrast=%.3f sat=%.3f warmth=%.3f haze=%.3f\n",
                r.is_open() ? 1 : 0, t[0], t[1], t[2], t[3], t[4], t[5], t[6], t[7]);
    std::fflush(stdout);
    if (i < secs) Sleep(1000);
  }
  return r.is_open() ? 0 : 1;
}
