// Fifth phone page. The companion publishes two atomic PNG slots in its own data folder.
// No URLs or caller-supplied filesystem paths are accepted by the probe.
void* g_phone_map_texture = nullptr;
std::string g_phone_map_revision;
double g_phone_map_retry = -1e9;

void phone_map_release() {
  if (g_phone_map_texture && g_ui && g_ui->UI_DestroyTexture)
    g_ui->UI_DestroyTexture(g_phone_map_texture);
  g_phone_map_texture = nullptr;
  g_phone_map_revision.clear();
}

void* phone_map_load(SPF_UI_API* ui, int slot) {
#ifdef _WIN32
  wchar_t root[32768];
  DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", root, 32768);
  if (!n || n >= 32768 || (slot != 0 && slot != 1) || !ui->UI_CreateTextureFromMemory) return nullptr;
  std::wstring path(root);
  path += L"\\"; path += tl_data_dir_w(); path += L"\\phone-map\\frame-" + std::to_wstring(slot) + L".png";
  FILE* file = nullptr;
  if (_wfopen_s(&file, path.c_str(), L"rb") || !file) return nullptr;
  std::vector<unsigned char> data(1024 * 1024 + 1);
  size_t count = std::fread(data.data(), 1, data.size(), file);
  std::fclose(file);
  // Check dimensions before asking the image decoder to allocate anything.
  const unsigned char png[] = {137,80,78,71,13,10,26,10};
  if (count < 24 || count > 1024*1024 || std::memcmp(data.data(), png, 8) ||
      data[16] || data[17] || data[18] != 1 || data[19] != 32 ||
      data[20] || data[21] || data[22] != 2 || data[23] != 16) return nullptr; // 288 x 528
  int w = 0, h = 0;
  void* texture = ui->UI_CreateTextureFromMemory(data.data(), count, &w, &h);
  if (texture && (w != 288 || h != 528)) {
    if (ui->UI_DestroyTexture) ui->UI_DestroyTexture(texture);
    return nullptr;
  }
  return texture;
#else
  (void)ui; (void)slot;
  return nullptr;
#endif
}

// 0.7.3: the truck as an arrow, turned every frame with the game's own heading. The app sends where the truck is on
// the shown image (map_tx / map_ty, image pixels) and where the game's north points on it (map_north, degrees).
void phone_map_arrow(Pen& p, const std::map<std::string, std::string>& m, float x, float y, float w, float h) {
  if (kv(m, "map_tx").empty() || kv(m, "map_ty").empty()) return;
  float tx = kvf(m, "map_tx", 144), ty = kvf(m, "map_ty", 264);
  double heading, gx, gz;
  { std::lock_guard<std::mutex> lk(g_state_mutex); heading = g_state.truck_data.world_placement.orientation.heading;
    gx = g_state.truck_data.world_placement.position.x; gz = g_state.truck_data.world_placement.position.z; }
  // every frame: from the app's last fix, moved by the live position (map_j = image pixels per game metre)
  const std::string j = kv(m, "map_j");
  float J[4];
  if (!kv(m, "map_gx").empty() && std::sscanf(j.c_str(), "%f,%f,%f,%f", &J[0], &J[1], &J[2], &J[3]) == 4) {
    const double dx = gx - kvf(m, "map_gx", (float)gx), dz = gz - kvf(m, "map_gz", (float)gz);
    if (std::fabs(dx) < 20000 && std::fabs(dz) < 20000) {
      tx += (float)(J[0] * dx + J[1] * dz); ty += (float)(J[2] * dx + J[3] * dz);
    }
  }
  if (tx < 0 || tx > 288 || ty < 0 || ty > 528) return;                     // off this image: wait for the next one
  const float a = (kvf(m, "map_north", 0) - (float)heading * 360.0f) * 0.01745329f;   // compass bearing on the map
  const float cx = x + tx / 288.0f * w, cy = y + ty / 528.0f * h, k = 11.0f * w / 288.0f;
  auto pt = [&](float f, float r, float sc, float& ox, float& oy) {      // f: ahead, r: to the right
    ox = cx + k * sc * (f * std::sin(a) + r * std::cos(a));
    oy = cy + k * sc * (-f * std::cos(a) + r * std::sin(a));
    if (p.pj) p.pj->map(ox, oy, ox, oy);
  };
  for (int layer = 0; layer < 2; ++layer) {                                // white outline, then the arrow
    const float sc = layer ? 1.0f : 1.3f;
    const uint32_t c = layer ? rgba(23, 216, 176) : rgba(255, 255, 255);
    float X[4], Y[4];
    pt(1.3f, 0, sc, X[0], Y[0]); pt(-0.9f, 0.85f, sc, X[1], Y[1]); pt(-0.4f, 0, sc, X[2], Y[2]); pt(-0.9f, -0.85f, sc, X[3], Y[3]);
    float ax[3] = {X[0], X[1], X[2]}, ay[3] = {Y[0], Y[1], Y[2]};          // two halves: the arrow is not convex
    float bx[3] = {X[0], X[2], X[3]}, by[3] = {Y[0], Y[2], Y[3]};
    p.ui->UI_DrawList_AddConvexPolyFilled(p.dl, ax, ay, 3, fade(c, p.a));
    p.ui->UI_DrawList_AddConvexPolyFilled(p.dl, bx, by, 3, fade(c, p.a));
  }
}

void page_map(Pen& p, const std::map<std::string, std::string>& m, float x, float y, float w, float h) {
  if (g_app_dir_phone.exchange(false)) phone_map_release();   // 2026-11-05: APPDIR changed - not the other app's frame
  const std::string rev = kv(m, "map_rev"), slot = kv(m, "map_slot");
  const double age = std::difftime(std::time(nullptr), (time_t)std::atoll(kv(m, "map_at", "0").c_str()));
  const bool ready = g_app_connected.load() && kv(m, "map_ready") == "1" && age >= -5 && age <= 120;
  if (!ready) {
    p.center(SPF_FONT_REGULAR, 13, x+w/2, y+80*p.s, MUTED,
             age > 120 && kv(m, "map_ready") == "1" ? "Map stale - waiting for update" : kv(m, "map_status", "Open LIVE weather in the app"));
    return;
  }
  const bool valid = !rev.empty() && rev.size() <= 24 &&
      rev.find_first_not_of("0123456789") == std::string::npos && (slot == "0" || slot == "1");
  const double now = std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
  if (valid && rev != g_phone_map_revision && now >= g_phone_map_retry) {
    g_phone_map_retry = now+2;
    if (void* next = phone_map_load(p.ui, slot == "1" ? 1 : 0)) {
      phone_map_release(); g_phone_map_texture = next; g_phone_map_revision = rev;
    }
  }
  if (!valid || rev != g_phone_map_revision || !g_phone_map_texture || !p.ui->UI_DrawList_AddImageQuad) {
    p.center(SPF_FONT_REGULAR, 13, x+w/2, y+80*p.s, MUTED, "Loading map..."); return;
  }
  // Full inner screen between status bar and page dots. 282:517 == 288:528, no stretching.
  float X[4] = {x, x+w, x+w, x};
  float Y[4] = {y, y, y+h, y+h};
  if (p.pj) for (int i=0; i<4; ++i) p.pj->map(X[i], Y[i], X[i], Y[i]);
  p.ui->UI_DrawList_AddImageQuad(p.dl, g_phone_map_texture, X[0],Y[0],X[1],Y[1],X[2],Y[2],X[3],Y[3],
                               0,0,1,0,1,1,0,1,fade(rgba(255,255,255),p.a));
  phone_map_arrow(p, m, x, y, w, h);
}
