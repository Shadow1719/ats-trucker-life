# Scopul lansării — 0.9.0 beta (public, free) → 1.0

Decizia lui the maintainer (2026-10-24): lansare publică gratuită la **0.9.0 beta**, apoi **1.0** când e lustruit. Lansăm
**DOAR ce e complet, testat și al nostru.** Restul îl adăugăm pe parcurs, pe măsură ce trece testul.

## Cele patru porți

Fiecare funcție primește un verdict:
- **READY** — completă, a noastră, stabilă de mult sau simplu de verificat. Intră în 0.9.
- **TEST** — a noastră, dar neverificată în joc. Intră DOAR dacă trece testul de azi (raportul completabil).
- **FREE (furnizor)** — vremea live și radio-ul rămân gratuite și sunt **selling points pentru varianta free**
  (decizia lui the maintainer). Pentru 0.9 beta 100% gratuită e ok (uz necomercial). Atenție: în clipa în care apare PRIMA
  cheie plătită în aplicație, furnizorul (Open-Meteo) consideră întreg produsul comercial, chiar și butonul gratis -
  deci confirmarea în scris a planului furnizorului e o poartă pentru lansarea PLĂTITĂ, nu pentru beta gratuită.
- **HOLD** — experimentală, incompletă sau nu complet a noastră. Nu intră în 0.9; o maturizăm.

„Testat” se leagă direct de raportul de azi: ce bifezi OK intră, ce iese la PROBLEM rămâne la TEST până se repară.

## Clasificare provizorie (se finalizează după raportul de azi)

### READY — intră în 0.9 (a noastră, stabilă)
- Telefon: `phone` (4 ecrane), `phone_web`, `phone_notes`
- Bani: `live_charge` (debitarea/creditarea reală), `economy`, `truck`, `prices`, `market`, `market_day`, `overweight`
- Ore & tură: `tacho`, `duty`, `inspections`, `long_stop`, `maint`, `pt_findings`
- Interfață: `look` (skin-uri **v6 + v7** — v5 RETRAS 0.73.80), `general`, `startup`, `display`, `quiet`, `keys`, `updates`.
  **UI unificat 0.73.80:** o singură fereastră WebView2 în proces (motor Tk ascuns pe fundal), fără flash/cmd/fereastră Edge
  separată; settings + panouri (prices/tags/truck/map) ca overlay-uri in-app cu blur. v6 (dark „Shift") = default,
  v7 (paper „Logbook") = alternativ. EXE `--windowed` verificat.
- Șofer: `needs`, `supplies`, `condition`
- Hartă: `map_cover`
- Vreme & cer (generate, ale noastre): `game_wx`, `storm`, `wx_fog`, `skies`, `daylight`, `season`
- Mod-uri generate din jocul tău: `bundle`, `econ_mod`, `physics`, `traffic`, `traffic_mod`, `park_mod`, `rain_mod`
- `bank`, `seat`, camera noastră (`camera` fără partea MotionCab)

### TEST — intră doar dacă trece azi
- Cercuri radiale: `radial`, `radial_x`
- Pompă & carduri: `pump`, `loyalty`, `shop`
- Inventar: `inventory`
- Pre-trip pe jos: `pretrip`
- Camionul ținut pe loc: `hold`
- Telefonul în cabină: `phone_cab` (avea ecran negru — de verificat)
- Camera de pe pat: `bunk`
- Somnul cu interacțiunea the other plugin: `sleep` (tasta/560 RW)
- Așteptări la încărcare: `waits`
- Scene & ciocănit: `knock`, `scenes` (vocile sunt ale noastre, fluxul e nou)
- Semafoare + lumini poliție: `lights` (luminile dădeau crash, reparate — de verificat)
- CB vocal: `cb`, `cb_rage`, `cb_lib`, `cb_wx`, `voice`, `reactions` (generate de noi, dar fluxul de testat)

### FREE (furnizor) — gratuite, selling points ale variantei free
- `live_wx` (radar + vreme live: Open-Meteo / RainViewer)
- `alerts` (avertizări meteo din furnizor)
- `cb_wx` (replici CB după vremea live)
- `radio` (posturi radio reale)

Rămân gratuite mereu. Confirmarea în scris a furnizorului e nevoie doar înainte de prima vânzare din aplicație
(nu pentru 0.9 beta gratuită), fiindcă un produs cu plată face întreg uzul comercial.

### DEP — se livrează, dar e „bonus”, nu bază
- `the walking plugin` (puntea the other plugin): se activează doar dacă ai the walking plugin; aplicația merge complet fără el. Cardul se ascunde
  singur dacă the other plugin nu e instalat.
- MotionCab în `camera`: GPL, livrat nemodificat, separat. Camera noastră e completă fără el.

### HOLD — NU intră în 0.9
- `parking` partea „lot plin / ilegal”: oprită din 0.55.12 (nu avem citirea camioanelor parcate reale). Restul din
  parking e ok.
- `cargo` (pilotul de 300 de mărfuri, experimental)
- `used_fleet` (generator de flotă, experimental)
- `rstop` (truck stops) — de confirmat stadiul
- `pt_findings`/`pretrip` partea de mers propriu („picioarele” noastre): clean-room neterminat; rămâne pre-trip rapid +
  puntea the other plugin până atunci.
- **Save editor** și **Fleet (preview)**: erau DOAR în v5. Odată cu retragerea v5 (0.73.80) ies din UI-ul public. Save
  editor rămâne eventual ca tool separat/avansat, nu în aplicația de zi cu zi; Fleet era preview neterminat.

## Pași spre 0.9
1. **Azi:** raportul de test. Fiecare TEST → READY sau rămâne.
2. Tai din build cardurile de Debug și tool-ul de compat (doar în build-ul public; developer-ul le păstrează).
3. Installer dublu-clic (vezi `from_gpt//installer.md`).
4. Împachetare curată (FĂCUT 0.73.78) + protecție cod (plan: `CODE_PROTECTION_PLAN.md`).
5. `THIRD_PARTY_NOTICES.md` la zi (SPF Apache-2.0, MotionCab GPL-3.0).
6. Verificare: free rulează complet fără cont, fără the other plugin, fără internet.
7. Numerotare: `0.9.0-beta` pe canalul public; `1.0.0` după lustruire.

Legat de: `patreon-monetization` (memorie), – (split, chei, installer).
