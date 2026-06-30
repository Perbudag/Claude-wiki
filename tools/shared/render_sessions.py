#!/opt/venv/bin/python
"""
Рендер транскриптов сессий Claude Code (JSONL) -> читаемый Markdown.

Источник : /workspace/.runtime/claude/projects/-workspace/*.jsonl
Назначение: /workspace/sessions_history/<session-id>.md  + INDEX.md

JSONL уже пишется самим Claude Code автоматически и переживает рестарт —
этот скрипт лишь делает читаемую, grep-friendly версию.

Режимы (--mode):
  1 | compact      — всё с сокращениями (по умолчанию).
  2 | gemini-full  — всё с сокращениями, но промпты/ответы Gemini целиком.
  3 | full         — без сокращений вообще.

Запуск:  /opt/venv/bin/python /workspace/tools/shared/render_sessions.py [--mode 1|2|3]
"""
import argparse
import json
import sys
from pathlib import Path
from datetime import datetime

SRC = Path("/workspace/.runtime/claude/projects/-workspace")
OUT = Path("/workspace/sessions_history")

# Лимиты по режимам: None = без обрезки.
# (think, tool_use_input, tool_result, gemini_input, gemini_result)
MODES = {
    "compact":     dict(think=600,  tool_in=200,  tool_out=400,  gem_in=200,  gem_out=400),
    "gemini-full": dict(think=600,  tool_in=200,  tool_out=400,  gem_in=None, gem_out=None),
    "full":        dict(think=None, tool_in=None, tool_out=None, gem_in=None, gem_out=None),
}
MODE_ALIASES = {"1": "compact", "2": "gemini-full", "3": "full"}


def trunc(s, n):
    s = str(s).strip()
    if n is None or len(s) <= n:
        return s
    return s[:n] + f" …[+{len(s)-n} символов]"


def fmt_ts(ts):
    if not ts:
        return ""
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ts


def is_gemini_tool(block):
    """tool_use относится к Gemini?"""
    name = (block.get("name") or "").lower()
    if "gemini" in name:
        return True
    if name == "bash":
        cmd = (block.get("input", {}) or {}).get("command", "")
        return "gemini" in cmd.lower()
    return False


def render_blocks(content, lim, gem_ids):
    """Сообщение -> список markdown-кусков. gem_ids — изменяемое множество id Gemini-вызовов."""
    out = []
    if isinstance(content, str):
        if content.strip():
            out.append(content.strip())
        return out
    if not isinstance(content, list):
        return out
    for b in content:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "text":
            if b.get("text", "").strip():
                out.append(b["text"].strip())
        elif t == "thinking":
            think = trunc(b.get("thinking", ""), lim["think"])
            if think:
                out.append(f"<details><summary>💭 размышление</summary>\n\n{think}\n\n</details>")
        elif t == "tool_use":
            gem = is_gemini_tool(b)
            if gem and b.get("id"):
                gem_ids.add(b["id"])
            limit = lim["gem_in"] if gem else lim["tool_in"]
            inp = json.dumps(b.get("input", {}), ensure_ascii=False)
            tag = "🟣 **Gemini · " if gem else "🔧 **"
            out.append(f"{tag}{b.get('name','?')}** `{trunc(inp, limit)}`")
        elif t == "tool_result":
            gem = b.get("tool_use_id") in gem_ids
            limit = lim["gem_out"] if gem else lim["tool_out"]
            c = b.get("content", "")
            if isinstance(c, list):
                c = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
            label = "🟣 *ответ Gemini:*" if gem else "↩️ *результат:*"
            out.append(f"{label} {trunc(c, limit)}")
    return out


def render_session(path, mode_name, lim):
    rows = []
    title = None
    first_ts = last_ts = None
    n_user = n_asst = 0
    gem_ids = set()
    for line in path.read_text(errors="replace").splitlines():
        try:
            o = json.loads(line)
        except Exception:
            continue
        typ = o.get("type")
        if typ == "ai-title" and not title:
            title = o.get("title") or o.get("text")
        if typ not in ("user", "assistant"):
            continue
        if o.get("isMeta"):
            continue
        msg = o.get("message", {})
        role = msg.get("role", typ)
        blocks = render_blocks(msg.get("content"), lim, gem_ids)
        if not blocks:
            continue
        ts = o.get("timestamp")
        first_ts = first_ts or ts
        last_ts = ts
        if role == "user":
            n_user += 1
        else:
            n_asst += 1
        head = "## 🧑 Пользователь" if role == "user" else "## 🤖 Claude"
        if ts:
            head += f"  ·  {fmt_ts(ts)}"
        rows.append(head + "\n\n" + "\n\n".join(blocks))

    sid = path.stem
    header = [
        f"# Сессия {sid}",
        f"- Заголовок: {title or '—'}",
        f"- Режим рендера: {mode_name}",
        f"- Начало: {fmt_ts(first_ts)}  ·  Конец: {fmt_ts(last_ts)}",
        f"- Сообщений: пользователь {n_user}, Claude {n_asst}",
        "",
        "---",
        "",
    ]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{sid}.md").write_text("\n".join(header) + "\n\n".join(rows) + "\n", encoding="utf-8")
    return {"sid": sid, "title": title or "—", "start": fmt_ts(first_ts),
            "end": fmt_ts(last_ts), "n_user": n_user, "n_asst": n_asst,
            "mtime": path.stat().st_mtime}


def main():
    ap = argparse.ArgumentParser(description="Рендер сессий Claude Code в Markdown")
    ap.add_argument("--mode", default="compact",
                    help="1|compact, 2|gemini-full, 3|full (по умолчанию compact)")
    args = ap.parse_args()
    mode_name = MODE_ALIASES.get(args.mode, args.mode)
    if mode_name not in MODES:
        ap.error(f"неизвестный режим: {args.mode}. Допустимо: {', '.join(MODES)} или 1/2/3")
    lim = MODES[mode_name]

    if not SRC.exists():
        print(f"Нет каталога транскриптов: {SRC}", file=sys.stderr)
        sys.exit(1)
    metas = [render_session(p, mode_name, lim) for p in sorted(SRC.glob("*.jsonl"))]
    metas.sort(key=lambda m: m["mtime"], reverse=True)
    idx = ["# История сессий", "",
           f"_Обновлено: {datetime.now().strftime('%Y-%m-%d %H:%M')} · "
           f"режим: {mode_name} · всего сессий: {len(metas)}_", ""]
    for m in metas:
        idx.append(f"- [{m['start']} → {m['end']}]({m['sid']}.md) — "
                   f"**{m['title']}** (👤{m['n_user']}/🤖{m['n_asst']}) `{m['sid'][:8]}`")
    (OUT / "INDEX.md").write_text("\n".join(idx) + "\n", encoding="utf-8")
    print(f"Готово: {len(metas)} сессий → {OUT}  (режим: {mode_name})")


if __name__ == "__main__":
    main()
