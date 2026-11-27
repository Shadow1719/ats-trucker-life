from __future__ import annotations

import argparse
import difflib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .parser import Document, SaveEditorError

ROOT = Path(__file__).resolve().parents[2]


def _decoder_candidates() -> list[Path]:
    result = []
    if getattr(sys, "_MEIPASS", None):
        result.append(Path(sys._MEIPASS) / "scs_tool.exe")
    result.extend(
        [
            Path(__file__).with_name("scs_tool.exe"),
            Path(sys.executable).with_name("scs_tool.exe"),
            Path.cwd() / "scs_tool.exe",
            ROOT / "scs_tool.exe",
        ]
    )
    return result


def decoder() -> Path:
    for candidate in _decoder_candidates():
        if candidate.exists():
            return candidate
    raise SaveEditorError(
        "scs_tool.exe was not found. The Windows companion package must "
        "include it; build it from scs_tools v1.1.0."
    )


def decode_save(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    if raw.startswith(b"SiiNunit"):
        return raw.decode("utf-8"), "plaintext_sii"

    tool = decoder()
    with tempfile.TemporaryDirectory(prefix="ats-save-editor-") as tmp:
        decoded = Path(tmp) / "decoded.sii"
        proc = subprocess.run(
            [str(tool), "sii", str(path), str(decoded)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0 or not decoded.exists():
            detail = (proc.stderr or proc.stdout).strip()
            raise SaveEditorError(
                f"scs_tool failed to decode {path}: "
                f"{detail or 'no diagnostic'}"
            )
        return decoded.read_text(encoding="utf-8"), "decoded_sii"


def read_money(path: Path) -> dict:
    text, source_format = decode_save(path)
    document = Document.parse(text)
    bank, field = document.money_account()
    return {
        "ok": True,
        "operation": "read",
        "source": str(path),
        "source_format": source_format,
        "unit_type": bank.unit_type,
        "unit_id": bank.unit_id,
        "attribute": field.name,
        "money": int(field.value),
    }


def write_money_copy(
    source: Path,
    output: Path,
    amount: int,
    *,
    keep_backup: bool = True,
) -> dict:
    if source.resolve() == output.resolve():
        raise SaveEditorError("Input and output must be different files.")
    if amount < 0 or amount > 2**63 - 1:
        raise SaveEditorError("money_account is outside Int64 range.")

    text, source_format = decode_save(source)
    document = Document.parse(text)
    bank, field = document.money_account()
    old_value = int(field.value)

    document.set_money_account(amount)
    new_text = document.text(text.endswith("\n"))

    diff = "".join(
        difflib.unified_diff(
            text.splitlines(keepends=True),
            new_text.splitlines(keepends=True),
            fromfile=str(source),
            tofile=str(output),
        )
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if keep_backup:
        backup = Path(str(source) + ".bak")
        shutil.copy2(source, backup)

    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="\n",
        dir=output.parent,
        prefix=output.name + ".",
        suffix=".tmp",
        delete=False,
    ) as tmp:
        tmp.write(new_text)
        temp_path = Path(tmp.name)

    try:
        os.replace(temp_path, output)
    finally:
        if temp_path.exists():
            temp_path.unlink()

    reread_text, reread_format = decode_save(output)
    reread = Document.parse(reread_text)
    reread_bank, reread_field = reread.money_account()
    verified = int(reread_field.value)

    if verified != amount:
        raise SaveEditorError(
            f"Post-write verification failed: expected {amount}, got {verified}."
        )

    return {
        "ok": True,
        "operation": "write_copy",
        "source": str(source),
        "output": str(output),
        "backup": str(backup) if backup else None,
        "source_format": source_format,
        "output_format": reread_format,
        "unit_type": reread_bank.unit_type,
        "unit_id": reread_bank.unit_id,
        "old_money": old_value,
        "new_money": verified,
        "verified": True,
        "diff": diff,
        "ats_load_mode": "plaintext game.sii; validate in ATS before replacing the working save",
    }


def _gui() -> int:
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("ATS Driver Expenses - Save Editor Companion")
    root.geometry("820x560")

    source = tk.StringVar()
    output = tk.StringVar()
    money = tk.StringVar()
    status = tk.StringVar(value="Choose an ATS game.sii copy.")
    current = tk.StringVar(value="")

    frame = ttk.Frame(root, padding=16)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(1, weight=1)

    ttk.Label(
        frame,
        text="ATS Driver Expenses - Save Editor Companion",
        font=("Segoe UI", 18, "bold"),
    ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 16))

    ttk.Label(frame, text="Input game.sii").grid(row=1, column=0, sticky="w")
    ttk.Entry(frame, textvariable=source).grid(row=1, column=1, sticky="ew")
    ttk.Button(frame, text="Browse...", command=lambda: _choose_source(source)).grid(
        row=1, column=2, padx=(8, 0)
    )

    ttk.Label(frame, text="Output game.sii").grid(row=2, column=0, sticky="w")
    ttk.Entry(frame, textvariable=output).grid(row=2, column=1, sticky="ew")
    ttk.Button(frame, text="Browse...", command=lambda: _choose_output(output)).grid(
        row=2, column=2, padx=(8, 0)
    )

    ttk.Label(frame, text="New money").grid(row=3, column=0, sticky="w")
    ttk.Entry(frame, textvariable=money).grid(row=3, column=1, sticky="ew")
    ttk.Label(frame, textvariable=current).grid(
        row=4, column=0, columnspan=3, sticky="w", pady=12
    )

    buttons = ttk.Frame(frame)
    buttons.grid(row=5, column=0, columnspan=3, sticky="w")
    ttk.Button(
        buttons, text="READ", command=lambda: _gui_read(source, current, money, status)
    ).pack(side="left", padx=(0, 8))
    ttk.Button(
        buttons, text="WRITE COPY", command=lambda: _gui_write(source, output, money, status)
    ).pack(side="left")

    ttk.Label(
        frame, textvariable=status, wraplength=760, justify="left"
    ).grid(row=6, column=0, columnspan=3, sticky="w", pady=16)

    ttk.Label(
        frame,
        text=(
            "The source save is never overwritten. ScsC/BSII are decoded by "
            "scs_tool, bank.money_account is edited structurally, the output "
            "is written as plaintext SiiN, and the output is reread."
        ),
        wraplength=760,
        justify="left",
    ).grid(row=7, column=0, columnspan=3, sticky="w")

    root.mainloop()
    return 0


def _choose_source(var):
    from tkinter import filedialog
    path = filedialog.askopenfilename(
        filetypes=[("ATS save", "game.sii"), ("SII", "*.sii"), ("All", "*.*")]
    )
    if path:
        var.set(path)


def _choose_output(var):
    from tkinter import filedialog
    path = filedialog.asksaveasfilename(
        defaultextension=".sii",
        filetypes=[("ATS save", "game.sii"), ("SII", "*.sii"), ("All", "*.*")]
    )
    if path:
        var.set(path)


def _gui_read(source, current, money, status):
    try:
        result = read_money(Path(source.get()))
        current.set(
            f"bank:{result['unit_id']}  money_account={result['money']}  "
            f"source={result['source_format']}"
        )
        money.set(str(result["money"]))
        status.set("READ OK. No file was modified.")
    except Exception as exc:
        status.set(str(exc))
        from tkinter import messagebox
        messagebox.showerror("READ failed", str(exc))


def _gui_write(source, output, money, status):
    try:
        if not source.get() or not output.get() or not money.get():
            raise SaveEditorError("Choose input, output and a new money value.")
        result = write_money_copy(
            Path(source.get()), Path(output.get()), int(money.get())
        )
        status.set(
            f"WRITE OK. {result['old_money']} -> {result['new_money']}. "
            "Output reread and verified. ATS validation is still required."
        )
        from tkinter import messagebox
        messagebox.showinfo(
            "Write verified",
            f"Output: {result['output']}\n"
            f"Backup: {result['backup']}\n"
            f"Money: {result['old_money']} -> {result['new_money']}\n\n"
            "ATS load validation is still required.",
        )
    except Exception as exc:
        status.set(str(exc))
        from tkinter import messagebox
        messagebox.showerror("WRITE failed", str(exc))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="ATS Driver Expenses functional Save Editor companion."
    )
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("gui")

    read = sub.add_parser("read")
    read.add_argument("input")

    write = sub.add_parser("set-money")
    write.add_argument("input")
    write.add_argument("output")
    write.add_argument("amount", type=int)
    write.add_argument("--no-backup", action="store_true")
    write.add_argument("--dry-run", action="store_true")

    args = parser.parse_args(argv)
    if args.command in (None, "gui"):
        return _gui()

    try:
        if args.command == "read":
            print(json.dumps(read_money(Path(args.input)), indent=2))
            return 0

        if args.dry_run:
            text, source_format = decode_save(Path(args.input))
            document = Document.parse(text)
            bank, field = document.money_account()
            old = int(field.value)
            document.set_money_account(args.amount)
            new = document.text(text.endswith("\n"))
            diff = "".join(
                difflib.unified_diff(
                    text.splitlines(keepends=True),
                    new.splitlines(keepends=True),
                    fromfile=args.input,
                    tofile=args.output,
                )
            )
            print(json.dumps({
                "ok": True,
                "dry_run": True,
                "source_format": source_format,
                "unit_id": bank.unit_id,
                "old_money": old,
                "new_money": args.amount,
                "diff": diff,
            }, indent=2))
            return 0

        print(json.dumps(
            write_money_copy(
                Path(args.input),
                Path(args.output),
                args.amount,
                keep_backup=not args.no_backup,
            ),
            indent=2,
        ))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
