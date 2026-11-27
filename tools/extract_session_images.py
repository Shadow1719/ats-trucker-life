"""The images the maintainer sent while I was working (queued prompts: "attachment" records) and the ones only kept in
"api-request-blob" records (direct user content, not tool results) -> Desktop\\Claude-GPT\\screenshots, no duplicates."""
import base64
import glob
import hashlib
import json
import os

DST = r"C:\Users\Administrator\Desktop\Claude-GPT\screenshots"
SRC = r"C:\Users\Administrator\.claude\projects\C--"
EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}

have = set()
for p in glob.glob(os.path.join(DST, "*")):
    if os.path.isfile(p):
        with open(p, "rb") as f:
            have.add(hashlib.sha1(f.read()).hexdigest())


def images(x):
    """Image blocks directly in a content list (not inside a tool_result)."""
    if isinstance(x, list):
        for p in x:
            if isinstance(p, dict) and p.get("type") == "image":
                yield p
    elif isinstance(x, dict) and x.get("type") == "image":
        yield x


added = 0
for tr in sorted(glob.glob(os.path.join(SRC, "*.jsonl"))):
    sid = os.path.basename(tr)[:8]
    last_ts = ""
    with open(tr, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            last_ts = str(e.get("timestamp") or last_ts)
            found = []
            if e.get("type") == "attachment":
                a = e.get("attachment") or {}
                pr = a.get("prompt")
                found += list(images(pr if isinstance(pr, list) else (pr or {}).get("content") if isinstance(pr, dict) else []))
            elif e.get("type") == "api-request-blob":
                for m in (e.get("message") or {}).get("messages", []) if isinstance(e.get("message"), dict) else []:
                    if m.get("role") == "user":
                        found += list(images(m.get("content")))
                c = (e.get("message") or {}).get("content") if isinstance(e.get("message"), dict) else None
                if (e.get("message") or {}).get("role", "user") == "user":
                    found += list(images(c))
            for n, p in enumerate(found):
                src = p.get("source") or {}
                if src.get("type") != "base64":
                    continue
                raw = base64.b64decode(src.get("data") or "")
                h = hashlib.sha1(raw).hexdigest()
                if h in have:
                    continue
                have.add(h)
                ts = last_ts[:19].replace(":", "").replace("-", "").replace("T", "_") or "unknown"
                name = f"{ts}_{sid}_q{n}{EXT.get(src.get('media_type'), '.png')}"
                with open(os.path.join(DST, name), "wb") as o:
                    o.write(raw)
                added += 1
                print(name, len(raw))
print("added", added)
