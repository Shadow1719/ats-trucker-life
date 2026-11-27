# Protecția codului + împachetare — plan (2026-10-24)

Doar plan și costuri. Nimic de implementat acum (decizia lui the maintainer). Se leagă de licențiere și installer (ping-pong-ul
cu GPT: –).

Principiul, spus de the maintainer: *„nu zic că nu poate fi reverse engineered, dar e totuși ceva.”* Ridicăm ștacheta, nu
promitem imposibilul.

## 1. Împachetare (FĂCUT în 0.73.78)

Folderul nostru din joc, `bin/win_x64/plugins/spfPlugins/SPFProbe`, conține acum doar:
`SPFProbe.dll · autostart.txt · config/ · logs/ · components.json`.

- Backup-urile (ale noastre: probe + framework) merg într-un singur loc, `%LOCALAPPDATA%/ATS-Trucker-Life/plugin-backup`,
  niciodată lângă DLL (ca SPF să nu încarce din greșeală o copie veche).
- Un singur log, în `logs/`.
- Marker-ul nu mai stă aruncat la rădăcina `plugins/`; e în folderul nostru, ca `components.json`.
- `plugin_housekeeping.tidy` strânge mizeria veche la pornire, cu ATS închis. Atinge doar fișierele noastre; SPF,
  MotionCab și the walking plugin nu sunt mutate niciodată.
- Releasul nu conține `.pdb / .exp / .lib / walk_host_test.exe` (deploy-ul copiază doar `SPFProbe.dll`; de verificat la
  fiecare build).

## 2. Ascunderea codului — plan

### Aplicația (Python)

Astăzi rulează din surse, cu Python-ul sistemului. Trei niveluri, de la slab la bun:

| Metodă | Ce face | Pro | Contra | Cost |
|---|---|---|---|---|
| PyInstaller singur | Împachetează într-un .exe | simplu | **nu e protecție** (se despachetează ușor) | gratis |
| Nuitka | Compilează Python → C → cod mașină | protecție bună + mai rapid; e deja în planul de licențiere | build mai lent; de testat că pornește curat | gratis (open-source) |
| PyArmor | Criptează/obfuschează bytecode, loader la rulare | făcut exact pentru asta; leagă și de mașină/cheie (se potrivește cu licența) | comercial; un loader în plus | ~$50–100/an (de verificat) |

**Recomandarea mea:** baza gratis compilată cu **Nuitka** (un `.exe`, fără Python separat de instalat). Partea plătită
rămâne module `.pyd` compilate, descărcate per cheie — aia e protecția reală, pentru că fișierele plătite nici nu ajung
în installer-ul gratis. PyArmor doar dacă vrem și legarea cheie↔mașină direct în cod; altfel Nuitka ajunge.

### Probe (DLL C++)

E deja cod mașină, greu de citit. În plus, ieftin:
- fără `.pdb` livrat (deja);
- string-urile sensibile ascunse (dacă apar vreodată chei/URL-uri — acum nu sunt în probe);
- **fără packere grele (VMProtect / Themida):** dau fals-pozitive la antivirus și se pot bate cu jocul. Un DLL care
  intră în ATS nu merită riscul. Probe-ul nici nu e secretul — valoarea e în logica aplicației și în conținut.

### Ce NU se poate ascunde

- Orice e pe PC-ul jucătorului poate fi, în principiu, spart. De aceea protecția reală e **conținutul plătit livrat de
  pe server, nu din installer**, legat de cheie/activare.
- Secretele (chei private de semnare, token-uri) nu stau niciodată în client. Doar cheia publică, pentru verificarea
  licenței.

## 3. Costuri de clarificat (întrebare la GPT, în cererea de licențiere)

- Nuitka: gratis, dar timp de build în pipeline.
- PyArmor: preț exact pe an.
- Fals-pozitive AV la Nuitka/PyInstaller și cum le reducem.

### Semnare cod (certificat Windows) — verificat 2026-10-24

Nu e nevoie de „o avere”. Două trepte:
- **0.9 beta (gratuit): Certum „Open Source Code Signing” în cloud — ~€49/an.** Persoană fizică, din UE, fără token USB
  (semnare în cloud). Valid în Windows. Capcană: **doar pentru software distribuit gratuit**; dacă semnezi ceva ce
  vinzi, se revocă. Numele apare ca „Open Source Developer <nume>”. Perfect pentru lansarea free.
- **Când vindem chei: certificat „Standard” comercial — ~$99–130/an** (SSL.com, Certum Standard). Permite software
  comercial, numele tău sau al firmei. (Cifra de ~$443 era un certificat scump; nu e necesar.)

De știut:
- Avertismentul **SmartScreen nu dispare instant** cu OV/Standard; reputația se adună pe măsură ce lumea descarcă.
  Instant doar cu **EV** (~$259–400/an + token) — nu merită la început.
- **Azure Trusted/Artifact Signing (~$10/lună):** la persoană fizică e **doar SUA/Canada**, deci nu pentru România ca
  persoană fizică; ar merge cu o firmă UE înregistrată.
- Din iunie 2023, certificatele OV/EV cer cheia pe token hardware sau HSM; variantele „cloud” (Certum SimplySign,
  SSL.com) ocolesc tokenul fizic.

Surse: Certum shop (Open Source SimplySign), My-SSL, SSL Dragon, Microsoft Learn (Trusted Signing).

Legat de: `patreon-monetization` (memorie),  (installer + chei).
