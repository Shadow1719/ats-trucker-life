# Cercetări făcute, încă nefolosite — plan (2026-11-06)

Cerut de the maintainer în noaptea de 5 spre 6 noiembrie: „fă și un plan cu ce avem research și n-am făcut nimic încă”.
Sursele sunt răspunsurile GPT din `Desktop\Claude-GPT\from_gpt`, memoria de proiect și ROADMAP.md.

Starea fiecărui punct:
- **nimic** — e doar cercetarea;
- **parțial** — există cod, dar cercetarea cere mai mult;
- **construit** — e în cod, însă netestat în joc unde nu scrie altfel.

Ordinea propusă e la final.

## 1. Camionul: anvelope, aerodinamică, uzură, frâne

| Ce | Cercetare | Stare | Ce ar însemna în joc |
|---|---|---|---|
| **Aerodinamică după cabină** (day cab / sleeper mic / sleeper mare) |  `aero.json`: 19 camioane, 61 de cabine, factori pe tip de cabină | **nimic** | O cabină de zi consumă mai mult la autostradă (factor ~1.08 față de sleeper mare la VNL, estimare). Consumul s-ar genera într-un mod local, ca frânele. |
| **Anvelope: rezistența la rulare și aderența** |  `tyres.csv` (56 de anvelope) + `grip_model.md`. Unități confirmate: `roll_resistance` în kg/t, implicit 5.5. | **nimic** | Anvelope „eco” înseamnă consum mai mic și aderență mai mică pe ud. Toate valorile sunt estimări (E1); trebuie calibrate în joc. |
| **Uzura anvelopelor** (textura tocită, explozii, tras de volan) | — | **construit ca addon gratuit al altcuiva** | Rhaiderr ets2-tire-wear (MIT) se instalează din aplicație. Pana noastră e în Mechanical. |
| **Uzura camionului și a remorcii** (motor, cutie, mentenanță după regim) |  + auditul DAMAGE_WEAR din 30 oct | **parțial** | Ratele globale de uzură sunt generate, iar carnetul de service există. Auditul a găsit că istoricul și mentenanța nu respectă încă §2–3, §6, §10–11 din . |
| **Frâne: căldură și oboseală** |  | **construit** | Brakes în Physics (Base): mai puțină frână doar când sunt calde, forța la rece rămâne ×1.00. |
| **Day cab peste tot** | brief 2026-10-09,  | **parțial** | Construit: somnul în scaun (50%), spațiul de depozitare (30%), camera de pat oprită. Lipsesc consumul (aero) și sunetul din cabină (mai jos). |

## 2. Cabina

| Ce | Cercetare | Stare | Note |
|---|---|---|---|
| **Sunetul din cabină după clasa cabinei** (premium izolată / de bază / day cab) | **Nu am găsit un REQ dedicat** în mailbox sau în memorie | **nimic** | Propunere: REQ nou la GPT despre nivelul de zgomot în cabină (dB la 65 mph) pe modele reale și cât diferă premium față de standard. Avem deja calea tehnică: sunetele noastre trec prin FMOD-ul jocului (core), cu poziții în cabină. |
| **Locuri de depozitare logice pe fiecare cabină** (idee Just Clutter: suport de pahar, masă, mijlocul cabinei) | the maintainer, 5 nov; doar mecanismul citit, nimic copiat | **plan** | Partea 1 e logica (ce încape unde, pe cabină); partea 2 e vizualul. `cab_storage.py` are deja zonele pentru day cab. |
| **Bucătăria din cabină**: frigidere, microunde pe modele |  | **parțial** | Frigiderul e cunoscut doar pe VNL 860; restul așteaptă randările . |
| **Culoarea reală din cabină** (Trucker Josh) |  | **parțial** | LUT-urile există (`recipes_luts.py`); compoziția live nu e terminată. |

## 3. Lumea și vremea

| Ce | Cercetare | Stare |
|---|---|---|
| **Heat haze după temperatura din joc** |  (shader ReShade, legat de temperatură) | **nimic** |
| **Evenimente pe drum și gropi** | `road-events-plan` | **parțial**: există `bumps.py` și detectorul din core, dar nu și evenimentele noastre din vanilla |
| **Tornadă 3D decorativă / în lume** | ROADMAP §7 | **parțial**: cerurile cu tornadă sunt construite, tornada în lume e doar testată |
| **Sunete de tunet, texturi, zoom de cameră** (comparația cu UGM) | `ugm-steam-comparison` | **nimic** |
| **Temperatura reală față de cea din joc**, explicată în aplicație + bifă „temperatură live” | propunerea din 5 nov | **nimic** |
| **Hartă 1:1 din date reale** | : verdictul e „prototip doar cu poartă”; ATS e la 1:20 | **nimic** (nerecomandat acum) |

## 4. Viața de șofer

| Ce | Cercetare | Stare |
|---|---|---|
| **Școli, permise, endorsements** (skills reale) |  | **nimic**: Open World are doar orașele și dealerii deblocați |
| **Asigurarea mărfii după încărcare** (chingi, lanțuri, sigiliu, reefer) | livrarea GPT din 28 oct (POSTLOAD) | **nimic**: depinde de detecția mărfii și de desenul 3D |
| **Mers pe jos la magazin / la următoarea livrare** | `walk-to-shop-plan` | **parțial**: `[F] Shop` la ușa benzinăriei (Needs) |
| **Șoferul 3D după fața din profil** | DRIVER_IDENTITY (4 nov) | **parțial**: testul magenta a mers |
| **Limitele parcărilor de odihnă + prețuri de motel** |  | **construit** (`sleep_place.py`, 0.74.17) |
| **Piața de camioane second-hand** |  | **construit** în Economy (`used_truck_mod`) |
| **Fleet** | `fleet-plan` | F1 e construit; așteaptă OK-ul tău |

## 5. Platforma

| Ce | Stare |
|---|---|
| Telefonul real ca ecran secundar (QR pe rețeaua locală) | **nimic** |
| Suport ETS2 (stratul de profil de joc) | **plan** (fazele 1–3) |
| Fumul de motor din țevile noastre (VNL 2018, Mack) | **parțial**: fumul e construit, locatorii noștri nu |
| Traseul planificat pe hartă cu o sursă de rute proprie (OSRM demo n-a mers niciodată) | **nimic**; e pe lista de dinainte de lansare |
| Precizia hărții, 3 pași (toate orașele ca ancore → map-matching → urma ta ca ancore) | pasul 1 e în lucru |

## Ordinea propusă

Primele două sunt mici și le simți imediat; restul cer întâi teste sau date.

1. **Aerodinamica + day cab la consum**. Un generator local, ca la frâne, cu bifă și valori editabile. Riscul e calibrarea, deci intră întâi în LAB.
2. **Sunetul din cabină după clasă.** Întâi un REQ la GPT (zgomotul real pe modele), apoi FMOD prin core.
3. **Uzura după **, corecțiile din auditul DAMAGE_WEAR (Mechanical).
4. **Locurile de depozitare pe cabină**, partea 1 (logica).
5. **Heat haze**, în Light & visuals.
6. **Anvelopele** ( `tyres.csv`): aderență și consum. Doar după ce merge 1, ca să nu amestecăm efecte.
7. Restul, după lansare.
