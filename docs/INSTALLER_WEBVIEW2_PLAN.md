# Installer + WebView2 bootstrap — plan (not yet implemented)

Status 2026-10-25: **plan only.** The app ships as a double-click EXE today; the hosted UI (0.73.80) needs the Microsoft
Edge **WebView2 Runtime**. This documents how a proper installer should detect and install it. the maintainer asked (2026-10-24):
"can't it check at install whether WebView2 exists and install it in the background if not, with a prior notice?" — yes.

## Why

The one visible window is a WebView2 control (pywebview + edgechromium). If the WebView2 Runtime is missing, the app
already **falls back** to the old separate-Edge-window path (so it never hard-crashes), but the clean single-window
experience needs the runtime. On Windows 11 it's preinstalled; on Windows 10 it ships with Edge and is present on the vast
majority of machines. So most users never see this step.

## Detection (verified on a source checkout)

WebView2 Evergreen Runtime is installed iff one of these registry values exists and its `pv` is non-empty and not `0.0.0.0`:

- `HKLM\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}` → `pv`  (64-bit OS, per-machine)
- `HKLM\SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}` → `pv`  (32-bit)
- `HKCU\SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}` → `pv`  (per-user install)

The GUID `{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}` is Microsoft's fixed client id for the Evergreen Runtime.

## Install (Microsoft-sanctioned)

Microsoft explicitly allows redistributing the **Evergreen Bootstrapper** `MicrosoftEdgeWebView2Setup.exe` (~2 MB). It
downloads and installs the runtime. Silent install:

```
MicrosoftEdgeWebView2Setup.exe /silent /install
```

Two options:
1. **Bundle** the ~2 MB bootstrapper with the installer and run it when detection fails (works even if the download CDN is
   slow; the bootstrapper still fetches the full runtime online).
2. **Download** the bootstrapper from Microsoft's evergreen link at install time, then run it.

Prefer (1) for reliability. Either way, **ask first** (a one-line consent: "Trucker Life needs Microsoft WebView2 (~a few
MB). Install it now?") before downloading/installing.

## Where it runs

- **Best:** inside the real installer (the double-click setup). Detect → if missing, show the consent → run the
  bootstrapper silently → continue. This is the right home; do it here when the installer is built.
- **Interim (optional):** a first-run check inside the app. On startup, if `_want_hosted` would be true but WebView2 is
  absent, show a consent dialog, run the bootstrapper, then launch hosted. If declined/offline → the existing fallback
  (separate window) runs, app still works. Treat as throwaway if the installer lands soon.

## Flow (either location)

```
installed? (registry check)
  ├─ yes → launch hosted WebView2 window
  └─ no  → consent prompt
            ├─ yes → run MicrosoftEdgeWebView2Setup.exe /silent /install → re-check → launch hosted
            └─ no / offline / install fails → fall back to separate-window path (app still runs); note it in the log
```

## Notes / guardrails

- The runtime install is **per-user** when the app isn't elevated (no admin needed) — fine for our double-click model.
- Never install silently without the prior consent (it's a download + install on the user's machine).
- Keep the fallback path forever — it's the safety net if anything about WebView2 fails.
- License: redistributing the bootstrapper is permitted by Microsoft's WebView2 distribution terms; cite the current terms
  when we ship the installer (verify the link is live at build time).

Related: `docs/LAUNCH_SCOPE_0.9.md` (step 3: double-click installer), `from_gpt/` (installer brief), memory
`feedback-webview-ui`.
