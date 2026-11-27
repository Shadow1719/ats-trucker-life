# Trucker Life

A companion app for American Truck Simulator: the real weather where you drive, the local radio, walking around your
truck, and more of the trucker's life through addons you switch on and off.

## Starting

- Start **Trucker Life** from the Start menu or the desktop shortcut, then start the game - or let the **Start game**
  button in the app's top bar start it for you.
- The app talks to the game through Trucker Life Core, a small plugin in the game's `bin\win_x64\plugins` folder. The
  app puts it there and keeps it up to date while ATS is closed.

## Addons

Every feature is an addon. All addon source code is included in the public release, including the formerly paid
Needs, Mechanical, CB and Law addons. The paid-addon store is closed. A change to enabled addons takes effect when
the app restarts. The original 0.83.0 interface may still contain legacy store and Patreon membership controls.

## Updates

The project is no longer actively developed. The last version is 0.83.0 (core 0.9.75), made for ATS 1.61 / 1.62.
The core uses game-memory addresses that change between ATS versions; an ATS update can stop affected features
until someone updates the addresses. There is no maintenance schedule or guaranteed response to issues or pull requests.

## Where your data is

- The app: `%LOCALAPPDATA%\Programs\Trucker Life`
- Your settings, logs and addons: `%LOCALAPPDATA%\TruckerLifeBase`

Uninstalling (Windows Settings > Apps) removes the app and asks whether to delete your settings and logs too. Choose No
to keep them: a reinstall picks up where you left off.

## Help and news

- Discord: https://discord.gg/Cc33Dv2k99
- YouTube: https://www.youtube.com/@BE_Shadow1719
- Patreon: https://www.patreon.com/shadow1719

## Legal

Trucker Life's source code is released under GPL-3.0; see LICENSE. Third-party components and assets retain their
own licences; see THIRD_PARTY_NOTICES.md and docs/BASE_THIRD_PARTY_NOTICES.md. Not affiliated with SCS Software.
American Truck Simulator is a trademark of SCS Software. Patreon support is an optional donation with no promised benefits.
