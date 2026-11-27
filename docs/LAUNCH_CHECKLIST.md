# Lista de lansare — 0.9.0 beta (public, gratuit, cost zero)

**ȚINTĂ: 1 noiembrie 2026 — International Truck Drivers Day.** Lansăm DOAR nucleul dovedit prin folosire; funcțiile care
depind de probe-ul nou și netestat rămân oprite și vin în 0.9.1 după testul lui the maintainer. Fără grabă: dacă nu e gata
curat, amânăm, nu lansăm ceva stricat.

Decizia lui the maintainer (2026-10-24): lansare publică gratuită, **nesemnată, fără nicio cheltuială**. Vedem dacă prinde
înainte de orice ban în plus. Monetizarea e amânată (vezi `patreon-monetization` în memorie). Lansăm **doar ce e
complet, testat și al nostru** (vezi `LAUNCH_SCOPE_0.9.md`).

Legenda: ✅ făcut · ⏳ în lucru / nu are nevoie de the maintainer · ⛔ are nevoie de the maintainer (test sau decizie).

## Împachetare și cod
- ✅ Folder curat în joc, backup-uri în `%LOCALAPPDATA%` (0.73.78).
- ✅ Exe cu metadata reală (nume, versiune în Properties): `tools/deploy/make_version_file.py`, legat în `build_exe.bat`.
- ✅ Plan de protecție cod (`CODE_PROTECTION_PLAN.md`) — nimic de implementat acum.
- ⏳ Build-ul public exclude natural testele și tool-urile (exe-ul bundează doar ce importă). De confirmat la primul build.
- ⏳ Cardurile de Debug: ascunse implicit (toggle în Settings). Pentru public, de evaluat dacă le lăsăm accesibile sau
  le ascundem complet.
- ⏳ Scos din orice pachet public: `tools/walk_compat_tool` (tool temporar de test).
- ⛔ Build + rulare exe pe un PC cu ecran (PyInstaller) — are nevoie de o mașină reală; sandbox-ul RDP nu are display.
- ⛔ De decis la build: `--console` (acum, apare o fereastră neagră de terminal — mai puțin curat, dar vezi erorile) vs
  `--windowed` (fără fereastra neagră, mai profesionist; erorile apar într-un dialog). Recomand `--windowed` pentru
  jucători, dar trebuie testat că pornește bine. De evaluat și `--onedir` în loc de `--onefile` (pornire mai rapidă,
  mai puține fals-pozitive antivirus).

## Legal / licențe
- ✅ `THIRD_PARTY_NOTICES.md` există (SPF Apache-2.0, MotionCab GPL-3.0). De verificat că e la zi la lansare.
- ✅ README jucători + ghid instalare + FAQ + anunț — livrate de GPT (engleză), pe NAS în `launch-text/` și în
  `from_gpt//`. ⚠️ **De tăiat lista de funcții** la ce trece testul de azi înainte de publicare (acum listează și
  funcții din zona TEST: CB vocal, pre-trip, poliție). Linkurile de release/feedback de completat la publicare.

## Installer (plan la `from_gpt//installer.md`)
- ⏳ Script Inno Setup: copiază aplicația, scurtături, găsește jocul (Steam `libraryfolders.vdf` + registru), instalează
  SPF + probe, dezinstalare curată. De scris; testarea finală cere o mașină reală.
- ⏳ Actualizare automată din GitHub releases (doar varianta free; `updater.py` există deja).

## Conținut și verificări
- ⛔ **Testul funcțional** (PDF-ul completabil + export diagnostic): decide ce din lista TEST intră în 0.9. Blocat până
  are the maintainer timp. Notarea automată din log-uri e gata (`tools/testdoc`).
- ⏳ Verificare prin cod/teste: free rulează fără cont, fără the other plugin, fără internet (unde se poate fără joc).
- ✅ Kill-switch multiplayer: scrieri doar în single player (deja în cod).

## Numerotare
- Canal public: `0.9.0-beta`. După lustruire: `1.0.0`.

## Ce NU facem acum
- Fără certificat de semnare (Windows arată SmartScreen; „More info → Run anyway” — normal pentru indie).
- Fără server, chei, abonament, Patreon. Totul gratuit până se dovedește interesul.

Legat de: `LAUNCH_SCOPE_0.9.md`, `CODE_PROTECTION_PLAN.md`, `patreon-monetization` (memorie), .
