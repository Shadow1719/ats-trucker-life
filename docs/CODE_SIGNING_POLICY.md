# Code signing policy

*Draft, 2026-11-03, for the open-source Trucker Life repository. SignPath Foundation's terms ask for this page, linked
as "Code signing policy" from the home page and the download / release pages. Not yet live.*

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by
[SignPath Foundation](https://signpath.org).

## What is signed

- **Signed:** the Trucker Life installer and the program files built from this repository: the Framework and the
  free addons. They are built automatically by this repository's GitHub Actions workflow, from the tagged source.
- **Not signed by SignPath:** the in-game core (TruckerLifeCore.dll). It is not part of this repository and not part
  of the installer. The app downloads it from the same GitHub release and checks it against the release's manifest,
  which carries the Trucker Life signature (Ed25519).
- **Not signed by us:** the third-party game plugins the app can install (MotionCab, Tyre wear, Truck dirt). They
  come unmodified from their authors' releases, pinned by SHA-256.

## Team roles

- **Committers and reviewers:** [@Shadow1719](https://github.com/Shadow1719). Changes from anyone
  else are reviewed before merge.
- **Approvers:** [@Shadow1719](https://github.com/Shadow1719). Every release is approved by hand before it is signed.

Every team member uses multi-factor authentication on GitHub and on SignPath.

## Privacy

See [PRIVACY.md](PRIVACY.md). The installer shows it before installing.
