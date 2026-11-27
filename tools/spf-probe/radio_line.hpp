// 0.8.3: the radio line on the phone's home page - the app's local radio (radio_ui.py): logo or call-letter badge,
// station, genre / city, signal bars, volume. The logo is one of two fixed 64 x 64 PNG slots the app writes
// (phone-map/radio-logo-<0|1>.png); no URLs or caller-supplied paths are accepted here.
void* g_radio_logo = nullptr;
std::string g_radio_logo_rev;
double g_radio_logo_retry = -1e9;

void radio_logo_release() {
  if (g_radio_logo && g_ui && g_ui->UI_DestroyTexture) g_ui->UI_DestroyTexture(g_radio_logo);
  g_radio_logo = nullptr;
  g_radio_logo_rev.clear();
}

void* radio_logo_load(SPF_UI_API* ui, int slot) {
#ifdef _WIN32
  wchar_t root[32768];
  DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", root, 32768);
  if (!n || n >= 32768 || (slot != 0 && slot != 1) || !ui->UI_CreateTextureFromMemory) return nullptr;
  std::wstring path(root);
  path += L"\\"; path += tl_data_dir_w(); path += L"\\phone-map\\radio-logo-" + std::to_wstring(slot) + L".png";
  FILE* file = nullptr;
  if (_wfopen_s(&file, path.c_str(), L"rb") || !file) return nullptr;
  std::vector<unsigned char> data(256 * 1024 + 1);
  size_t count = std::fread(data.data(), 1, data.size(), file);
  std::fclose(file);
  const unsigned char png[] = {137, 80, 78, 71, 13, 10, 26, 10};
  if (count < 24 || count > 256 * 1024 || std::memcmp(data.data(), png, 8) || data[16] || data[17] || data[18] ||
      data[19] != 64 || data[20] || data[21] || data[22] || data[23] != 64) return nullptr;   // 64 x 64 only
  int w = 0, h = 0;
  void* texture = ui->UI_CreateTextureFromMemory(data.data(), count, &w, &h);
  if (texture && (w != 64 || h != 64)) {
    if (ui->UI_DestroyTexture) ui->UI_DestroyTexture(texture);
    return nullptr;
  }
  return texture;
#else
  (void)ui; (void)slot;
  return nullptr;
#endif
}

// Draws the card at (x, y), width w; returns its height (0 = the radio is off).
float radio_line(Pen& p, const std::map<std::string, std::string>& m, float x, float y, float w) {
  if (kv(m, "radio_on") != "1") return 0;
  const float s = p.s, h = 56 * s, L = 40 * s;
  p.rect(x, y, x + w, y + h, CARD, 14);
  const float lx = x + 8 * s, ly = y + 8 * s;
  // the logo, if the app has one for this station
  const std::string rev = kv(m, "radio_logo_rev"), slot = kv(m, "radio_logo_slot");
  const bool valid = !rev.empty() && rev.size() <= 24 && rev.find_first_not_of("0123456789") == std::string::npos &&
                     (slot == "0" || slot == "1");
  const double now = std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
  if (valid && rev != g_radio_logo_rev && now >= g_radio_logo_retry) {
    g_radio_logo_retry = now + 2;
    if (void* next = radio_logo_load(p.ui, slot == "1" ? 1 : 0)) {
      radio_logo_release(); g_radio_logo = next; g_radio_logo_rev = rev;
    }
  }
  const std::string call = kv(m, "radio_call");
  if (valid && rev == g_radio_logo_rev && g_radio_logo && p.ui->UI_DrawList_AddImageQuad) {
    p.rect(lx, ly, lx + L, ly + L, rgba(255, 255, 255, 235), 8);
    float X[4] = {lx, lx + L, lx + L, lx}, Y[4] = {ly, ly, ly + L, ly + L};
    if (p.pj) for (int i = 0; i < 4; ++i) p.pj->map(X[i], Y[i], X[i], Y[i]);
    p.ui->UI_DrawList_AddImageQuad(p.dl, g_radio_logo, X[0], Y[0], X[1], Y[1], X[2], Y[2], X[3], Y[3],
                                   0, 0, 1, 0, 1, 1, 0, 1, fade(rgba(255, 255, 255), p.a));
  } else if (!call.empty()) {                                   // the call letters in a badge, a colour per station
    unsigned hsh = 2166136261u;
    for (char c : call) hsh = (hsh ^ static_cast<unsigned char>(c)) * 16777619u;
    const uint32_t cols[] = {rgba(231, 76, 60), rgba(52, 152, 219), rgba(155, 89, 182), rgba(230, 126, 34),
                             rgba(26, 188, 156), rgba(241, 196, 15), rgba(46, 204, 113), rgba(236, 72, 153)};
    p.circle(lx + L / 2, ly + L / 2, L / 2, cols[hsh % 8]);
    p.center(SPF_FONT_BOLD, call.size() > 4 ? 10.0f : 11.0f, lx + L / 2, ly + L / 2 - 8 * s, rgba(255, 255, 255), call);
  } else {
    p.circle(lx + L / 2, ly + L / 2, L / 2, rgba(255, 255, 255, 30));
    p.center(SPF_FONT_REGULAR, 16, lx + L / 2, ly + L / 2 - 10 * s, MUTED, ICON_FA_RADIO);
  }
  // station and genre / city; signal bars and volume on the right
  const float tx = lx + L + 10 * s, rx = x + w - 10 * s;
  p.text(SPF_FONT_BOLD, 14, tx, y + 9 * s, INK, kv(m, "radio_name", "Radio"));
  std::string sub = kv(m, "radio_sub");
  if (sub.size() > 24) sub = sub.substr(0, 23) + "...";
  p.text(SPF_FONT_REGULAR, 12, tx, y + 31 * s, MUTED, sub);
  const float sig = kvf(m, "radio_sig", 0) / 100.0f;
  const int bars = sig <= 0 ? 0 : sig < 0.25f ? 1 : sig < 0.5f ? 2 : sig < 0.75f ? 3 : 4;
  const uint32_t on = sig < 0.25f ? rgba(231, 76, 60) : sig < 0.5f ? rgba(243, 156, 18) : rgba(52, 199, 89);
  for (int i = 0; i < 4; ++i) {
    const float bh = (4 + 3 * i) * s, bx = rx - 18 * s + i * 5 * s;
    p.rect(bx, y + 22 * s - bh, bx + 3 * s, y + 22 * s, i < bars ? on : rgba(255, 255, 255, 50), 1);
  }
  p.right(SPF_FONT_REGULAR, 11, rx, y + 32 * s, MUTED,
          std::string(ICON_FA_VOLUME_HIGH) + " " + kv(m, "radio_vol", "0") + "%");
  return h;
}
