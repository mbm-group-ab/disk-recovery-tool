"""Write the AI-translated UI texts of a Flutter app (owner rule 2026-12-20: every app offers English, فارسی,
Svenska, हिन्दी, 中文, العربية). English and Farsi are written by hand in the app's own Dart map; the other
languages are translated from English once through mbm-ai and committed in a generated Dart file. Run again
after English texts change: only keys missing from the generated file are sent, keys English no longer has
are dropped.

    python tool/translate_ui.py --dart lib/i18n.dart --out lib/i18n_ai.g.dart --app "what the app is"
    python tool/translate_ui.py ... --langs hi,zh,ar        # the languages to write (default sv,hi,zh,ar)

The English block is the map literal after `'en': {` (or `--block`). Values are Dart string literals, adjacent
literals are joined. Placeholders `{name}`, `%s`/`%d`/`%1$s` and line breaks must come back unchanged, or the
text is kept out and the run fails (run again).

Needs `pip install httpx` and an mbm-ai key: MBM_AI_KEY, or plans/keys/mbm-ai-tools.key next to the repos.
mbm-ai listens on the VPS loopback only; when nothing answers at 127.0.0.1:8031 an SSH tunnel is opened for
the run (same as didban's scripts/translate_strings.py).
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
KEYS = next((p / "plans" / "keys" for p in ROOT.parents if (p / "plans" / "keys").exists()), ROOT / "keys")
MBM_AI_URL = os.environ.get("MBM_AI_URL", "http://127.0.0.1:8031").rstrip("/")
NAMES = {"sv": "Swedish", "hi": "Hindi", "zh": "Simplified Chinese", "ar": "Modern Standard Arabic"}
TOKENS = re.compile(r"\{[A-Za-z0-9_]+\}|%(?:\d+\$)?[sd]|%%|\n")


def _string(src: str, i: int) -> tuple[str, int]:
    """Parse one Dart string literal at src[i] ('...', "...", r'...', '''...'''); return (value, end)."""
    raw = src[i] == "r"
    if raw:
        i += 1
    q = src[i]
    triple = src[i:i + 3] == q * 3
    end_q = q * 3 if triple else q
    i += 3 if triple else 1
    out = []
    while not src.startswith(end_q, i):
        c = src[i]
        if c == "\\" and not raw:
            n = src[i + 1]
            out.append({"n": "\n", "t": "\t", "r": "\r"}.get(n, n))
            i += 2
            continue
        if c == "$" and not raw:
            raise SystemExit(f"interpolation in a text at {src[i:i + 30]!r}: not supported")
        out.append(c)
        i += 1
    return "".join(out), i + len(end_q)


def block(src: str, marker: str) -> dict[str, str]:
    """The `'key': 'text'` entries of the map literal that starts right after [marker]."""
    start = src.find(marker)
    if start < 0:
        return {}
    i = start + len(marker)
    out: dict[str, str] = {}
    ws = re.compile(r"(\s|//[^\n]*\n)*")
    while True:
        i = ws.match(src, i).end()
        if src[i] == "}":
            return out
        key, i = _string(src, i)
        i = ws.match(src, i).end()
        assert src[i] == ":", src[i - 20:i + 20]
        i = ws.match(src, i + 1).end()
        parts = []
        while src[i] in "'\"" or (src[i] == "r" and src[i + 1] in "'\""):
            s, i = _string(src, i)
            parts.append(s)
            i = ws.match(src, i).end()
        if not parts:
            raise SystemExit(f"not a text literal for {key!r}: {src[i:i + 40]!r}")
        out[key] = "".join(parts)
        if src[i] == ",":
            i += 1


def per_key(src: str, marker: str) -> dict[str, str]:
    """Entries of a per-key table: `'key': { <marker> 'text', ... }` (e.g. marker `AppLanguage.en:`)."""
    out: dict[str, str] = {}
    ws = re.compile(r"(\s|//[^\n]*\n)*")
    for m in re.finditer(r"(['\"])([A-Za-z0-9_]+)\1\s*:\s*\{\s*" + re.escape(marker), src):
        i = ws.match(src, m.end()).end()
        parts = []
        while src[i] in "'\"" or (src[i] == "r" and src[i + 1] in "'\""):
            t, i = _string(src, i)
            parts.append(t)
            i = ws.match(src, i).end()
        out[m.group(2)] = "".join(parts)
    return out


def dart(s: str) -> str:
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'").replace("$", "\\$").replace("\n", "\\n") + "'"


def key() -> str:
    k = os.environ.get("MBM_AI_KEY", "").strip()
    if not k and (KEYS / "mbm-ai-tools.key").exists():
        k = (KEYS / "mbm-ai-tools.key").read_text(encoding="utf-8").strip()
    if not k:
        raise SystemExit("set MBM_AI_KEY (or plans/keys/mbm-ai-tools.key)")
    return k


def up() -> bool:
    try:
        return httpx.get(f"{MBM_AI_URL}/health", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


def tunnel() -> None:
    if up() or MBM_AI_URL != "http://127.0.0.1:8031":
        return
    ssh = subprocess.Popen(["ssh", "-N", "-L", "8031:127.0.0.1:8031", "deploy@216.9.226.9",
                            "-i", str(KEYS / "job_finder_deploy"), "-o", "IdentitiesOnly=yes",
                            "-o", "ExitOnForwardFailure=yes"])
    atexit.register(ssh.terminate)
    for _ in range(40):
        time.sleep(0.5)
        if up():
            return
    raise SystemExit(f"mbm-ai does not answer at {MBM_AI_URL}")


def translate(texts: dict[str, str], lang: str, app: str) -> dict[str, str]:
    system = (
        f"You translate the UI strings of {app} from English into {NAMES[lang]}. Write natural, short "
        f"{NAMES[lang]} as a native app would. Keep exactly as they are: placeholders in braces like {{name}}, "
        "format arguments like %s, %d and %1$s, line breaks, emoji, URLs, e-mail addresses, product and brand "
        "names (MBM, MBM Account, MBM Group, Google, Telegram, WhatsApp, Android, iPhone) and the app's own "
        "name. Answer with one JSON object mapping each given key to its translation, and nothing else."
    )
    out: dict[str, str] = {}
    items = list(texts.items())
    for start in range(0, len(items), 40):
        batch = dict(items[start:start + 40])
        for attempt in range(3):
            try:
                r = httpx.post(f"{MBM_AI_URL}/v1/generate", headers={"Authorization": f"Bearer {key()}"},
                               json={"prompt": json.dumps(batch, ensure_ascii=False), "system": system,
                                     "json_mode": True, "max_tokens": 16000, "privacy": "public",
                                     "quality": "best"}, timeout=300)
                r.raise_for_status()
                reply = r.json()["text"]
                data = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
                break
            except (httpx.HTTPError, ValueError) as e:
                print(f"  {lang}: batch failed ({e}), retry")
        else:
            continue
        for k, en in batch.items():
            t = str(data.get(k, "")).strip("\u200b")
            if en and not t.strip():
                print(f"  {lang}/{k}: empty")
            elif sorted(TOKENS.findall(t)) != sorted(TOKENS.findall(en)):
                print(f"  {lang}/{k}: placeholders changed: {t!r}")
            else:
                out[k] = t
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dart", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--app", required=True)
    ap.add_argument("--block", default="'en': {")
    ap.add_argument("--var", default="aiTexts")
    ap.add_argument("--per-key", help="read a per-key table: the marker before each English text, e.g. 'AppLanguage.en:'")
    ap.add_argument("--langs", default="sv,hi,zh,ar")
    a = ap.parse_args()
    src = (ROOT / a.dart).read_text(encoding="utf-8")
    english = per_key(src, a.per_key) if a.per_key else block(src, a.block)
    if not english:
        raise SystemExit(f"no English block {a.block!r} in {a.dart}")
    out_path = ROOT / a.out
    old = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
    langs = a.langs.split(",")
    result: dict[str, dict[str, str]] = {}
    for lang in langs:
        have = {k: v for k, v in block(old, f"'{lang}': {{").items() if k in english}
        missing = {k: v for k, v in english.items() if k not in have}
        print(f"{lang}: {len(have)} kept, {len(missing)} to translate")
        if missing:
            tunnel()
            have.update(translate(missing, lang, a.app))
        lost = [k for k in english if k not in have]
        if lost:
            raise SystemExit(f"{lang}: no good translation for {lost}; run again")
        result[lang] = {k: have[k] for k in english}
    lines = [
        "// GENERATED by tool/translate_ui.py from the English texts of " + a.dart + ": do not edit by hand.",
        "// " + ", ".join(NAMES[x] for x in langs) + " translated by AI (mbm-ai) once and committed.",
        "// ignore_for_file: lines_longer_than_80_chars",
        "",
        f"const Map<String, Map<String, String>> {a.var} = {{",
    ]
    for lang in langs:
        lines.append(f"  '{lang}': {{")
        lines += [f"    {dart(k)}: {dart(v)}," for k, v in result[lang].items()]
        lines.append("  },")
    lines.append("};")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
