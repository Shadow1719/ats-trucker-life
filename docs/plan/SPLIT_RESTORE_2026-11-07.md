# Readucerea a ce mergea înainte de separarea pe addonuri (2026-11-07)

Cerut de the maintainer pe 7 noiembrie, după o seară cu multe lucruri care nu mai mergeau (poliția, sunetele, inventarul,
CB, cântarul):

> „audit complet > repari ce am vorbit în seara asta > audit > readuci ce ai scos atunci > audit > build doar când
> ești absolut sigur. Ce mergea să meargă și acum; apoi le scoatem punctual.”

**Referința „înainte”** e aplicația de dezvoltare: `companion/desktop_ui.py` combină toate componentele (58), exact ca
înainte de separare. **„Acum”** e build-ul Base cu toate addonurile instalate (`base_app.py` + `modules.py`).

**Auditul automat** e în `tools/audit/split_audit.py`. Verificările:
- **C1:** comutatoare ținute oprite în Base cu toate addonurile instalate;
- **C2:** carduri de setări fără addon;
- **C3:** module care nu se livrează nicăieri, deși sunt cerute;
- **C4:** fișiere căutate în locul greșit sau lipsă din build;
- **C5:** regulile de cheltuieli;
- **C6:** componentele aplicației de dinainte care lipsesc din Base.

## Cauzele (trei tipare care se repetă)

1. **Base ține oprite comutatoarele** care nu aparțin niciunui addon. Unele carduri și chei nu erau trecute la niciun
   addon: poliția, bucătăria, cerurile, pompa, registrul. Înainte de 0.78.2, orice comutator al unui addon încă
   neîncărcat era oprit și salvat așa.
2. **Fișiere căutate „lângă cod”.** Codul unui addon caută sunetele sau datele lângă el, dar ele sunt în Framework:
   pașii, ușa, centura, iconul modurilor.
3. **Bucăți neincluse în niciun build:** motorul de reguli de cheltuieli (deci și inventarul), sezonul, fumul de
   motor.

## Faza 1: auditul 1 (făcut)
Rezultat: C1 15, C2 15, C3 14, C4 21, C5 2, C6 16. Toate sunt detaliate mai jos.

## Faza 2: reparațiile din seara asta (în lucru)
- [x] Ecranul de așteptare la orice salt (core 0.9.64 SKIPFX), cu bara de progres.
- [x] Rampa pornește doar la LOAD/UNLOAD.
- [x] Săgeata de pe hartă.
- [x] Inventarul se umple singur la magazin și la alimentare.
- [x] Poliția (`scenes` → Law & Road) și prompturile din cabină (`cab_kitchen`, `cab_points`, `bunk_point`,
  `cab_anim` → Driver's needs).
- [x] Cerurile, pompa, registrul și încărcarea live au proprietar.
- [x] Restaurarea, o singură dată, a comutatoarelor oprite din greșeală.
- [x] Sunetele de pași, ușă și centură (C4): `res.find`.
- [ ] CB-ul la ce vezi în jur: aștept logul.
- [ ] Cântarul („You got weighed” de două ori la 60 mph): aștept logul.

## Faza 3: readus ce s-a pierdut la separare
| Ce | Cum | Stare |
|---|---|---|
| Fișierele căutate lângă cod (C4) | un singur loc care găsește fișierele, în Framework sau în addon | ✓ |
| `parking_texts.csv` (Hours) | livrat cu addonul | ✓ (plus datele tuturor addonurilor gratuite) |
| Motorul de reguli de cheltuieli (C5) | înapoi în Framework, ca înainte; Base pornește cu regulile | ✓ |
| Sezonul (anotimpul) | `season_ui.py` în addonul Weather | ✓ |
| Fumul de motor (`engine_smoke`) | cu Mechanical, cu sprite-ul lui | ✓ |
| Camera din cușetă (`bunk`) | cardul trece la Sleep | ✓ |
| Telefonul în mână (`phone_web`) | trece la Driver's needs (plătit, ca în inventar) | ✓ |

**Nu se readuc**, pentru că au fost scoase prin decizia ta, nu de separare: interfața veche Tk/v5, integrarea TM
(Interop, Mods menu, Mods settings), Fleet, ReShade-ul vechi, Climate live, telefonul din grilă, Dev Tools,
`keys_ui`, editorul vechi de profil și „Adjust all prices” (economy_on). Le pot readuce dacă le vrei.

## Auditul 2: curat (C1–C6 = 0); suita completă: 1705 teste OK; core-urile 0.9.64 compilează.

## Faza 4: auditul 2, suita completă, build local fără upload, pornirea app-ului compilat și citirea logurilor, apoi livrarea
