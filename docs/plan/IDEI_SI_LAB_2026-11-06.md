# Trucker Life — toate ideile, LAB-ul și cercetările nefolosite (2026-11-06)

Cerut de the maintainer pe 6 noiembrie: „toate ideile de până acum, toate REQ-urile care n-au ajuns nici măcar în LAB, și ce avem
în LAB”, ca bază pentru un roadmap pe termen lung.

Surse:
- inventarul de funcții din 4 noiembrie, cu deciziile tale (`Desktop\Trucker Life\Trucker_Life_decizii_2026-11-04.json`);
- memoria de proiect a lui Claude;
- ROADMAP.md;
- `docs/plan/CERCETARI_NEFOLOSITE_2026-11-06.md`;
- cererile către GPT (`Desktop\Claude-GPT\to_gpt`).

Stările din LAB sunt **cele din 4 noiembrie**. Unde știu că s-a schimbat ceva de atunci, scrie în coloana „Acum”. Ce
are „de verificat” nu l-am confirmat în cod sau în joc la scrierea documentului.

---

## 1. LAB — construite, dar neconfirmate în joc

Regula ta (4 nov): în LAB intră tot ce nu e complet, testat și confirmat de tine în joc. Jucătorii nu le văd. Ies câte
una: test → reparat → confirmat → update la addon-ul ei.

Coloana „Decizia ta” e cea din inventar: **lansare** = păstrăm la lansarea addon-ului, **după** = după lansarea lui,
**discutăm**, **–** = nedecis.

### Framework (gratuit, partea comună)
| Funcție | Starea (4 nov) | Decizia ta | Acum |
|---|---|---|---|
| Încărcarea addon-urilor (semnate, pornit / oprit din Addons) | parțial | după | merge pe laptop de la 0.75; staged la update din 0.78.3 |
| Update aplicație + core | parțial | lansare | update-ul public 0.75.1 → 0.76.0 confirmat de tine („curat”) |
| Update separat pe addon | netestat | lansare | **0.79.0**: catalogul pe canal, pe server; niciun update de addon încă livrat |
| Licențele addon-urilor plătite | netestat | – | Polar production; **magazinul închis** din 7 nov; cumpărarea reală netestată |
| Trucker Life online (promo: Patreon, YouTube, Discord, bug) | netestat | – | butonul de suport (cod TL-XXXX) merge, arhivele ajung pe Desktop |

### Addon-uri gratuite
| Addon | Funcție | Starea (4 nov) | Decizia ta | Acum |
|---|---|---|---|---|
| Realistic game settings | 33 de setări de realism puse o dată pe profil | netestat | – | |
| Open world | Orașe vizitate + dealeri descoperiți | netestat | lansare | testat de tine doar cu vechiul game editor |
| Physics (Brakes & weight) | Frâne care simt greutatea și obosesc la coborâre | probleme | lansare | frâna de mână reparată în 0.78.2; aștept testul tău |
| Real Economy | Profil de prețuri + Prices & rules | netestat | renunțăm | |
| Real Economy | Asigurarea lunară | netestat | renunțăm | |
| Real Economy | Banca (împrumut după livrări) | probleme | renunțăm | |
| Real Economy | Mod-ul de economie (plata pe remorcă, motorina pe stat ...) | parțial | lansare | |
| Real Economy | Piața de încărcături | parțial | lansare | |
| Real Economy | 300 de mărfuri noi (pilot) | parțial | lansare | |
| Real Economy | Camioane second-hand variate | probleme | renunțăm | |
| Real Economy | Flota din save (doar citire) | netestat | renunțăm | |
| Hours & Logbook | Statusul de serviciu (ca un ELD) | netestat | – | |
| Hours & Logbook | Ceasurile US + avertizare (11 h / 14 h / 30 min / 70 h) | netestat | – | |
| Hours & Logbook | Calendarul cu jurnalul zilei | netestat | – | |
| Hours & Logbook | Așteptarea la rampă (ATRI 2024) | netestat | – | |
| Tachograph | Tahograful vorbit | OK | lansare | **bug-ul a revenit**: spune și cât mai ai de condus pe săptămână |
| Skies & tornadoes | Cerurile în 16K | probleme | renunțăm | perechea de ceruri se re-descarcă din 0.78.3 |
| Sleep anywhere | Somn oriunde | probleme | lansare | crash-ul după somn reparat în 0.78.1 (core 0.9.60); dial-ul fără așteptare |
| Game mods | Lumina fotografică + cerul live | parțial | renunțăm | |
| Game mods | Parcările jocului | probleme | renunțăm | |
| Save editor | Profil nou cu setup-ul tău | parțial | renunțăm | |
| Save editor | Editorul de save | parțial | renunțăm | |
| Light & visuals | ReShade (umbre, reflexii, ceață volumetrică) | parțial | renunțăm | |
| Weather | Vânt în copaci | parțial | renunțăm | |
| Mod-uri mici | Uzura cauciucurilor (mod generat) | netestat | renunțăm | înlocuit de planul „anvelope sincronizate” (§2) |
| Mod-uri mici | Murdăria pe camion | probleme | renunțăm | înlocuit de planul „spălătoria noastră” (§2) |
| Walk | Mers fluid cu TAA (Snowymoon) | – | – | 0.78.3: camera interpolată; aștept testul tău |
| Walk | Cele 3 stiluri de prompt | – | – | 0.78.2; aștept testul tău |
| Weather | Lumina din cabină noaptea, soarele jos + parasolarele | – | – | 0.78.0; aștept testul tău |

### Addon-uri plătite
| Addon | Funcție | Starea (4 nov) | Decizia ta | Acum |
|---|---|---|---|---|
| Driver's needs | Inventarul (tasta I) | probleme | renunțăm | |
| Driver's needs | Magazinul din parcare + provizii | netestat | – | |
| Driver's needs | Bucătăria din cabină (frigider, microunde, canapea) | netestat | – | promptul de cabină retrimis după reconectare (0.78.1) |
| Driver's needs | Starea șoferului (noaptea proastă se simte) | netestat | – | |
| Driver's needs | Opriri mai lungi când o nevoie e peste 90 % | netestat | – | |
| Mechanical | Pană de cauciuc pe drum | parțial | după | |
| Mechanical | Fum de motor după uzură | netestat | – | |
| Mechanical | Aderență: gheață neagră, vânt lateral | netestat | – | |
| Mechanical | Întreținere după intervalele producătorului | netestat | – | |
| Law & Road | Parcări pline (deduse din cum parchezi) | probleme | – | |
| Law & Road | Cazierul șoferului | netestat | – | |

### Unelte de test (nu ajung la jucători)
Lumina volumetrică F0–F4, ochii obosiți + lumina live (ReShade vechi), lista altor mod-uri din folderul jocului:
construite, netestate. Testele și declanșatoarele din Dev Tools: parțial.

---

## 2. Idei neîncepute (nici în LAB)

### Din inventarul din 4 nov
| Idee | Addon | Decizia ta | Ce știm |
|---|---|---|---|
| Școlile pentru permise și ADR (timp și bani, nu XP) | Hours / Open world | – |  primit |
| Examenul ADR (2026-11-07): loading screen + 1-3 întrebări reale cu variante; greșești = pici examenul; timp + bani cheltuiți oricum | Open world | – | notat |
| Jante negre de la praful de frână, progresiv (2026-11-07) | Truck dirt fork / Mechanical | – | ușor: strat nou + slot liber în shader, inel jantă, după frânare; jurnal 2026-11-07 |
| Parbriz: aburit, zgârieturi, fisuri (2026-11-07) | Truck dirt fork | – | mediu-greu: re-desenăm parbrizul după joc; abur din vremea reală + dezaburire |
| Urme de cauciuc pe asfalt la virajele strânse cu remorca (2026-11-07) | Truck dirt fork | – | cel mai greu: decal-uri în lume, alunecarea laterală a roților remorcii |
| Volanul trage după avarie, frâne slabe simțite | Mechanical | după | planul de efecte pe input (SDK) |
| Mers pe jos până la magazin și la livrare | Walk | după | `[F] Shop` la ușa benzinăriei există (Needs) |
| Evenimente pe drum și gropi | Game mods | – | ; `bumps.py` și detectorul din core există |
| Aer care tremură de căldură (heat haze) | Light & visuals | – |  |
| Repararea economiei (împrumuturi, dobânzi, registru: E1–E4) | Real Economy | – | auditul din 27 oct,  |
| Modul de șofer angajat (plată pe milă / oră / așteptare) | Real Economy | – | grila Hub Group salvată |
| Flota care lucrează cu meniul Company | Real Economy | – | planul F1 așteaptă OK-ul tău |
| Gătit la microunde | Needs | – |  |
| Suport pentru ETS2 | Framework | – | , planul pe 3 faze |
| Servicii live noi cu early access pe Patreon | Framework | – | variantele de sondaj nealese |
| Virtualizarea codului pentru verificarea licenței | Framework | – | doar dacă apar addon-uri sparte |
| Fața din profil pe șoferul 3D | QoL | renunțăm | testul magenta a mers |
| Zoom mai departe la camera exterioară | QoL | renunțăm | din comparația cu Ultimate Graphics Mod |
| Tunete legate de furtunile reale | Skies | renunțăm |  (sunetul unei furtuni cu tornadă) |
| Tornadă 3D în lume | Skies | renunțăm | test din 0.70.2 |
| Asigurarea mărfii după încărcare (chingi, lanțuri, sigiliu) | Mechanical | renunțăm | livrarea GPT POSTLOAD din 28 oct |

### Idei noi, după 4 nov
| Idee | Data | Ce știm / de ce depinde |
|---|---|---|
| **Spălătoria noastră** (prompt doar pe jos, costă bani și timp, textura noastră) | 6 nov | fork Truck dirt cu declanșator din afară (`C:\ade\forks\truck-dirt`); vine cu addon-ul de mers pe jos |
| **Anvelope sincronizate**: pana noastră + textura tocită din Tyre wear, aderența scade cu uzura | 6 nov | „nu renunțăm la nimic”; fork cu declanșator; aderența întâi în LAB |
| **Restricții de oraș pentru camioane** (zile / zone interzise ca în realitate + blocajele noastre, notificare pe telefon) | 6 nov |  la GPT; calendarul din joc există |
| **Autostopiști** (pasager în cabină; om pe marginea drumului) | 7 nov | pasagerul = model static pe locul de accesoriu de pe scaun (`toyseat`, 19 camioane); omul pe drum = crearea de oameni în lume, nerezolvată; prima variantă: abordat pe jos la truck stop; risc legal FMCSA 392.60 → Law & Road |
| **Oameni în lume** (mecanici, pietoni lângă camion) | 6 nov | mover-ii jocului cunoscuți; lipsește crearea lor în timpul jocului (Ghidra, cu tine pe RDP la test) |
| **Telefonul tău real ca ecran secundar** (QR pe rețeaua locală) | 5 nov | nimic construit |
| **Locuri de depozitare logice pe fiecare cabină** (suport de pahar, masă ...) | 5 nov | `cab_storage.py` are zonele pentru day cab |
| **Sunetul din cabină după clasa cabinei** | 6 nov | fără REQ încă; calea tehnică (FMOD prin core) există |
| **Aerodinamica + day cab la consum** | 6 nov |  `aero.json`; generator local, ca la frâne |
| **Anvelope: consum și aderență pe tip** | 6 nov |  `tyres.csv` (56 de anvelope, valori estimate) |
| **Uzura după ** (corecțiile din auditul DAMAGE_WEAR) | 30 oct | parțial în Mechanical |
| **Fum din țevile noastre** (VNL 2018, Mack) | 3 nov | fumul e construit; locatorii noștri nu |
| **Graphics ca Snowymoon**: trecerile noastre în core (faza B) | 3 nov | studiu făcut; faza A = ReShade |
| **Traseul pe hartă din sursa noastră** (OSRM demo n-a mers) | – | pe lista de dinainte de lansare |
| **Precizia hărții** (toate orașele ca ancore → map-matching → urma ta) | – | pasul 1 în lucru; offset-ul de lângă Edmonton |
| **Versiunea aplicației după versiunea ATS-ului** (downgrade doar la ce e compatibil) | 27 oct | regula „orice versiune de ATS” există din 6 nov |
| **Supravegherea abuzului de licențe** (o cheie pe prea multe PC-uri → semnal pe Discord) | 7 nov | propus, neconstruit |
| **Pachete plătite marcate per cumpărător** | 7 nov | doar dacă apare un pachet scurs |
| **Sezoanele în calendar** (piață, plată de sărbători, săptămâna CVSA, facturi) | 15 oct | calendarul de bază e construit |
| **Ledger fazele 3–4** (costuri de accident, accidente fără amendă) | 12 oct | |
| **Skip de timp** (așteptare la rampă, fără curse, tasta de somn, programul docurilor) | 15 oct | fezabil cu SKIP din core |

---

## 3. Cercetări GPT care n-au ajuns nici în LAB

| REQ | Ce conține | Stare |
|---|---|---|
|  | Mod-uri de „evenimente aleatorii” și cum le observă o aplicație | nefolosit (evenimente pe drum) |
|  | Evenimente reale pe drumuri în SUA + cum merg în ATS | nefolosit |
|  | Ce aude un șofer într-o furtună cu tornadă (sunete) | nefolosit |
| b / 053c | Șoferul la persoana întâi, mâinile pe volan (stări) | nefolosit |
|  | API-ul public Trucky: puncte de interes pe hartă | nefolosit (ar ajuta la „toate benzinăriile, firmele, cântarele” pentru mersul la magazin) |
|  | Profilele noastre de lumină (climă / soare) | parțial (lumina fotografică e în „renunțăm”) |
|  | Recolorare pe teme + generatorul de skin-uri | nefolosit |
|  | Pozițiile difuzoarelor pe cabine (radio din direcția reală) | nefolosit; de verificat |
|  | Economie live / comună între jucători (ca Elite Dangerous) — fezabilitate | nefolosit |
|  | Calendar vizual în aplicație (trecut + viitor estimat) | nefolosit |
|  | Inelul radial pe două niveluri, cu favorite | nefolosit |
|  | Portret pentru fiecare personaj din scene | de verificat |
|  | Replici: dispecer, pre-trip, gheață și vânt, accident | textele livrate; de verificat ce e înregistrat și folosit |
|  | LUT / culoarea reală din cabină | parțial |
|  | ETS2 | plan |
|  | Frigidere și microunde pe modele | parțial (doar VNL 860) |
|  | Aerodinamică + anvelope | nefolosit |
|  | Heat haze | nefolosit |
|  | Școli, permise, endorsements | nefolosit |
|  | Hartă 1:1 din date reale | verdict: nu acum (ATS e la 1:20) |
|  | Teasere pentru lansare | trimis; de verificat dacă a livrat |
|  | Restricții de oraș pentru camioane | trimis; de verificat dacă a livrat |

---

## 4. Retrase sau „renunțăm” (doar ca să nu se piardă)
- Restart + Dev addon (fw-05), comutatorul pentru fișierele noastre din joc (fw-10).
- Telefonul pe grila de ventilație cu ecranul nostru (free-12).
- Unlock profil din save editor (dublează Open world).
- Tot ce ținea de integrarea cu alte mod-uri (TR, RW, meniul de mod-uri, setările tuturor): retras pe 4 nov, „zero
  referințe”.
- Interfața v5.

## Cum mergem mai departe (propunerea lui Claude)
1. LAB-ul cu decizia „lansare” întâi, câte unul: Sleep, Physics, Open world, economia (mod, piață, mărfuri),
   tahograful (bug-ul săptămânal). Fiecare = test al tău → reparat → confirmat → update de addon (din 0.79.0 fără
   update de aplicație).
2. Apoi ideile care țin oamenii aproape (vizibile, des întâlnite): spălătoria, anvelopele sincronizate, restricțiile
   de oraș, autostopiștii la truck stop.
3. Cercetările mari (ETS2, economia comună, oamenii pe drum) rămân pentru când se vede interesul.
