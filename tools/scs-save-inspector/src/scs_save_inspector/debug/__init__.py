"""DEBUG-ONLY save mutation utilities for local test-profile setup.

Nothing under this package is imported by the read-only inspector, the
production companion, or the runtime. It exists solely to speed up local
test workflows (for example, giving a disposable test save enough money to
buy a truck) and must always be invoked explicitly against an explicit
input/output pair. It never touches a player's real save implicitly.
"""

from __future__ import annotations
