# Save Actuator v2

Headless first production slice for ATS Driver Expenses.

## Command

python -m companion.save_editor_v2.actuator charge-money <save> <amount> [transaction-id]

The actuator:

- resolves `economy.bank -> bank.money_account`;
- subtracts the requested amount, never below zero;
- changes exactly one existing SiiN line;
- preserves every other line/block byte-for-byte at the text level;
- creates a transaction journal before mutation;
- writes through a same-directory temporary file + atomic replace;
- creates a transaction-specific backup before replacement;
- reloads and verifies the resulting save;
- treats the same transaction id as idempotent;
- recovers a journal left pending after a process crash;
- refuses unsafe encoded-save writes rather than silently converting ScsC/BSII.

The implementation deliberately does not reconstruct the entire SII save model. This is the narrow money actuator slice; Claude review must determine whether this should be replaced by the full TS-SE-Tool v97 engine before merge.
