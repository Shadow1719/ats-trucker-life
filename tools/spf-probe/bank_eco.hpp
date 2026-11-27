// 0.8.62: the game's bank, live (GPT REQ_088: SPF 1.2.6 / 1.2.7 added an Economy API - balance, debt flag, credit
// limit, active loans, loan offers). READ-ONLY here (the maintainer: "test what is there on 1.2.5 first, then upgrade SPF as a
// step of its own"): the probe stays built on the 1.2.5 headers and runs on both. It asks the framework its version
// and only then reads SPF_Core_API's appended `economy` field (1.2.6+); the loan functions need 1.2.7+. On 1.2.5
// nothing here does anything.
// Every ~5 s on the game thread (the API is game-thread only), when something changed: the event "bank"
//   {"v":"1.2.7","ready":true,"balance":n,"debt":false,"credit":n,"loan_limit":n,
//    "loans":[{"remaining":n,"amount":n,"start":day,"rate":0.05,"weeks":n}],"offers":[{"amount":n,"rate":r,"weeks":n}]}
#include "spf_economy_api_127.h"

namespace {
struct CoreTail127 {            // SPF_Core_API as 1.2.6+ lays it out: the 1.2.5 struct, then the appended pointers
  SPF_Core_API core;
  SPF_Economy_API* economy;
  void* mail;
};
SPF_Economy_API* g_eco = nullptr;
bool g_eco_loans = false;       // 1.2.7+: the loan functions exist in the struct
std::string g_eco_ver, g_eco_last;
std::chrono::steady_clock::time_point g_eco_at{};

int ver_num(const std::string& v) {                     // "1.2.7" -> 10207
  int a = 0, b = 0, c = 0;
  sscanf_s(v.c_str(), "%d.%d.%d", &a, &b, &c);
  return a * 10000 + b * 100 + c;
}
}  // namespace

void eco_init(const SPF_Core_API* api, SPF_Environment_API* env, SPF_Environment_Handle* env_h) {
  char buf[32] = {0};
  if (env && env_h && env->Env_GetFrameworkVersion) env->Env_GetFrameworkVersion(env_h, buf, sizeof(buf));
  g_eco_ver = buf;
  const int v = ver_num(g_eco_ver);
  if (api && v >= 10206) {
    g_eco = reinterpret_cast<const CoreTail127*>(api)->economy;
    g_eco_loans = v >= 10207;
  }
  log_line("bank", "framework " + (g_eco_ver.empty() ? std::string("?") : g_eco_ver) +
                       (g_eco ? (g_eco_loans ? ": economy API with loans" : ": economy API (no loans before 1.2.7)")
                              : ": no economy API (needs SPF 1.2.6+) - the bank stays read from the saves"));
}

// 0.8.68 (SPF 1.2.7 upgrade): the app's CHARGE / CREDIT through the framework's own bank calls (the game's
// ProcessBankDeposit / Withdrawal) instead of the memory search that ATS 1.61.3 broke ("Player finder: not_found").
// Same contract as the memory path: single player only (checked by the caller), compare-and-set against the money the
// app saw, never below zero, read back, each id once per game run, at most $1,000,000 / $100,000. The calls are
// game-thread only: the command thread queues, eco_tick runs them and sends charge_result / credit_result.
struct EcoTx { std::string id; int64_t amount = 0, expected = 0; bool credit = false; };
std::mutex g_eco_mu;
std::deque<EcoTx> g_eco_q;
std::set<std::string> g_eco_done;
std::atomic<int64_t> g_eco_bal{INT64_MIN};    // the balance read on the game thread (INT64_MIN = not ready)

bool eco_live() { return g_eco && g_eco->ECO_IsReady && g_eco->ECO_AddMoney && g_eco_bal.load() != INT64_MIN; }

bool eco_enqueue(const std::string& id, int64_t amount, int64_t expected, bool credit) {
  if (!eco_live()) return false;
  std::lock_guard<std::mutex> lk(g_eco_mu);
  g_eco_q.push_back({id, amount, expected, credit});
  return true;
}

std::string eco_result(const std::string& id, bool ok, const char* reason, int64_t before, int64_t after) {
  std::string safe;
  for (char c : id) if (c != '"' && c != '\\') safe += c;
  std::ostringstream o;
  o << "{\"id\":\"" << safe << "\",\"ok\":" << (ok ? "true" : "false") << ",\"reason\":\"" << reason
    << "\",\"before\":" << before << ",\"after\":" << after << ",\"via\":\"spf_economy\"}";
  return o.str();
}

void eco_run_queue() {                                   // game thread
  std::deque<EcoTx> q;
  { std::lock_guard<std::mutex> lk(g_eco_mu); q.swap(g_eco_q); }
  for (const auto& t : q) {
    const char* ev = t.credit ? "credit_result" : "charge_result";
    if (g_eco_done.count(t.id)) {
      snapshot_and_queue(ev, eco_result(t.id, true, "duplicate", t.expected, t.expected + (t.credit ? t.amount : -t.amount)));
      continue;
    }
    if (t.amount <= 0 || t.amount > (t.credit ? 100000 : 1000000)) { snapshot_and_queue(ev, eco_result(t.id, false, "bad_amount", 0, 0)); continue; }
    if (!g_eco->ECO_IsReady()) { snapshot_and_queue(ev, eco_result(t.id, false, "not_confirmed", 0, 0)); continue; }
    const int64_t cur = g_eco->ECO_GetBalance();
    if (cur != t.expected) { snapshot_and_queue(ev, eco_result(t.id, false, "money_changed", cur, cur)); continue; }
    const int64_t next = t.credit ? cur + t.amount : cur - t.amount;
    if (!t.credit && next < 0) { snapshot_and_queue(ev, eco_result(t.id, false, "insufficient", cur, cur)); continue; }
    if (!g_eco->ECO_AddMoney(t.credit ? t.amount : -t.amount)) {
      snapshot_and_queue(ev, eco_result(t.id, false, "write_failed", cur, cur));
      continue;
    }
    const int64_t check = g_eco->ECO_GetBalance();
    g_eco_bal.store(check);
    if (check != next) { snapshot_and_queue(ev, eco_result(t.id, false, "verify_failed", cur, check)); continue; }
    g_eco_done.insert(t.id);
    log_line("bank", std::string(t.credit ? "credit " : "charge ") + t.id + " " + std::to_string(cur) + " -> " +
                         std::to_string(next) + " (SPF economy)");
    snapshot_and_queue(ev, eco_result(t.id, true, t.credit ? "credited" : "charged", cur, next));
  }
}

void eco_tick() {                                        // game thread, every frame; works every ~5 s
  if (!g_eco || !g_eco->ECO_IsReady) return;
  if (g_eco->ECO_IsReady()) {                            // 0.8.68: the balance every frame + the app's charges
    g_eco_bal.store(g_eco->ECO_GetBalance());
    eco_run_queue();
  } else {
    g_eco_bal.store(INT64_MIN);
  }
  const auto now = std::chrono::steady_clock::now();
  if (now - g_eco_at < std::chrono::seconds(5)) return;
  g_eco_at = now;
  if (!g_eco->ECO_IsReady()) return;
  std::ostringstream j;
  j << "{\"v\":\"" << g_eco_ver << "\",\"ready\":true,\"balance\":" << g_eco->ECO_GetBalance()
    << ",\"debt\":" << (g_eco->ECO_GetDebtFlag() ? "true" : "false") << ",\"credit\":" << g_eco->ECO_GetCreditLimit()
    << ",\"loan_limit\":" << g_eco->ECO_GetLoanLimit();
  if (g_eco_loans) {
    j << ",\"loans\":[";
    const int n = (std::min)(16, (int)g_eco->ECO_GetActiveLoanCount());
    for (int i = 0; i < n; ++i) {
      SPF_ECO_ActiveLoanInfo l{};
      if (!g_eco->ECO_GetActiveLoan(i, &l)) continue;
      j << (i ? "," : "") << "{\"remaining\":" << l.remaining << ",\"amount\":" << l.amount << ",\"start\":" << l.startDay
        << ",\"rate\":" << l.rate << ",\"weeks\":" << l.weeks << ",\"can_repay\":"
        << (g_eco->ECO_CanRepayLoan(i) ? "true" : "false") << "}";
    }
    j << "],\"offers\":[";
    const int m = (std::min)(8, (int)g_eco->ECO_GetOfferCount());
    for (int i = 0; i < m; ++i) {
      SPF_ECO_LoanOfferInfo o{};
      if (!g_eco->ECO_GetOffer(i, &o)) continue;
      j << (i ? "," : "") << "{\"amount\":" << o.amount << ",\"rate\":" << o.rate << ",\"weeks\":" << o.weeks << "}";
    }
    j << "]";
  }
  j << "}";
  const std::string s = j.str();
  if (s == g_eco_last) return;
  g_eco_last = s;
  snapshot_and_queue("bank", s);
}
