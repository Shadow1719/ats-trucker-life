# ATS Driver Expenses Save Editor Companion

This is a separate minimal companion. It does not depend on the older
application versions.

Workflow:

1. Open a real ATS game.sii copy.
2. Plain SiiN is read directly; ScsC/BSII is decoded by the bundled scs_tool.
3. Resolve economy.bank -> bank.money_account.
4. Change the Int64 money value.
5. Write an explicit output game.sii copy as plaintext SiiN.
6. Reread the output and verify the changed value.
7. Keep a .bak of the original input by default.

CLI:

python -m companion.save_editor_functional read path\to\game.sii

python -m companion.save_editor_functional set-money path\to\game.sii path\to\game-edited.sii 2500000

python -m companion.save_editor_functional set-money path\to\game.sii path\to\game-edited.sii 2500000 --dry-run

python -m companion.save_editor_functional gui

The Windows release bundles scs_tool.exe, so the user does not need Rust.

The write path deliberately produces plaintext SiiN rather than inventing a
ScsC/BSII encoder. SCS documents text save format support; g_save_format 2
forces text save creation. The output must still be loaded in ATS before it
is considered accepted for that installation.

No source save is overwritten by the companion.


CI note: companion workflow runs package tests before Windows packaging.
