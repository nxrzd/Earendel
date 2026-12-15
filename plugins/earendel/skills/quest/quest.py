#!/usr/bin/env python3
"""Earendel Quests: XP for code you write yourself, in your real projects.

Run from anywhere inside a git repo. No dependencies beyond Python 3.8+ and git.
State lives in learning/xp.json in the repo, plus a copy of every finished quest
in ~/.earendel/history.jsonl so a dashboard can roll up all your projects.

  quest.py scan [--limit N]          list quest candidates (TODO/FIXME, GitHub issues)
  quest.py start "<title>" [--difficulty easy|normal|hard|boss] [--ref file:line|#12]
  quest.py hint <0-6>                record the highest hint level you needed
  quest.py event predict|attempt|test-first|teach-back
  quest.py done [--ai] [--note TEXT] finish the quest and score it
  quest.py drop                      abandon the active quest (no XP, no penalty)
  quest.py stats [--days N]          level, XP, streak, and Hands-on %
  quest.py trace <score 0-100> [--flow NAME]   score a flowscope Predict round
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

BASE_XP = {"easy": 50, "normal": 100, "hard": 200, "boss": 400}
BONUS = {"predict": 0.10, "attempt": 0.10, "test-first": 0.20, "teach-back": 0.20}
TRACE_XP = 40  # a perfect flowscope Predict round
# Highest hint level used -> share of the quest's XP you keep.
HINT_MULT = {0: 1.0, 1: 1.0, 2: 0.75, 3: 0.75, 4: 0.5, 5: 0.5, 6: 0.0}
MARKERS = {"TODO": "easy", "FIXME": "normal", "BUG": "normal", "HACK": "normal", "XXX": "normal"}
AI_TRAILER = re.compile(
    r"^co-authored-by:.*(claude|anthropic|copilot|codex|openai|chatgpt|gemini|cursor|devin)",
    re.I | re.M)
AI_TAG = re.compile(r"\[ai\]", re.I)
SKIP_DIRS = ("node_modules/", "dist/", "build/", "vendor/", ".min.", "learning/")


# --------------------------------------------------------------------------- helpers

def git(*args: str, cwd: Path | None = None) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or f"git {' '.join(args)} failed")
    return r.stdout


def repo_root() -> Path:
    try:
        return Path(git("rev-parse", "--show-toplevel").strip())
    except (RuntimeError, FileNotFoundError):
        sys.exit("Run this inside a git repository.")


def today() -> str:
    return dt.date.today().isoformat()


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def level_for(xp: int) -> int:
    """Level n starts at 50 * (n-1)^2 XP: 0, 50, 200, 450, 800, ..."""
    return int(math.sqrt(max(xp, 0) / 50)) + 1


def xp_for_level(n: int) -> int:
    return 50 * (n - 1) ** 2


class Store:
    def __init__(self, root: Path):
        self.root = root
        self.path = root / "learning" / "xp.json"
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self.data = {"version": 1, "repo": root.name, "xp": 0, "days": [],
                         "active": None, "quests": [], "traces": []}

    def save(self) -> None:
        self.path.parent.mkdir(exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def touch_day(self) -> None:
        if today() not in self.data["days"]:
            self.data["days"].append(today())

    def active(self) -> dict:
        q = self.data.get("active")
        if not q:
            sys.exit("No active quest. Start one with: quest.py start \"<title>\"")
        return q


def streak(days: list[str]) -> int:
    have = set(days)
    d = dt.date.today()
    if d.isoformat() not in have:  # today not done yet: the streak is still alive from yesterday
        d -= dt.timedelta(days=1)
    n = 0
    while d.isoformat() in have:
        n += 1
        d -= dt.timedelta(days=1)
    return n


def history(entry: dict) -> None:
    home = Path(os.environ.get("EARENDEL_HOME", Path.home() / ".earendel"))
    try:
        home.mkdir(parents=True, exist_ok=True)
        with (home / "history.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass  # the per-repo file is the source of truth


# --------------------------------------------------------------------------- authorship

def commits_since(root: Path, since: str | None, days: int | None = None) -> list[dict]:
    """Commits by anyone, with whether each looks AI-written and its line count."""
    args = ["log", "--no-merges", "--numstat", "--format=\x1e%H\x1f%an\x1f%B\x1f"]
    if since:
        args.append(f"{since}..HEAD")
    elif days:
        args.append(f"--since={days}.days")
    try:
        out = git(*args, cwd=root)
    except RuntimeError:
        return []
    commits = []
    for chunk in out.split("\x1e")[1:]:
        sha, author, body, stats = (chunk.split("\x1f") + ["", "", "", ""])[:4]
        lines = 0
        for row in stats.strip().splitlines():
            parts = row.split("\t")
            if len(parts) == 3 and parts[0].isdigit():
                if not any(s in parts[2] for s in SKIP_DIRS):
                    lines += int(parts[0])
        ai = bool(AI_TRAILER.search(body) or AI_TAG.search(body.splitlines()[0] if body else ""))
        commits.append({"sha": sha[:10], "author": author, "ai": ai, "lines": lines})
    return commits


def hands_on(commits: list[dict]) -> tuple[int, int]:
    mine = sum(c["lines"] for c in commits if not c["ai"])
    ai = sum(c["lines"] for c in commits if c["ai"])
    return mine, ai


# --------------------------------------------------------------------------- commands

def cmd_scan(a, root: Path) -> None:
    found = []
    pat = r"\b(" + "|".join(MARKERS) + r")\b[:(]?"
    try:
        out = git("grep", "-n", "-I", "-E", pat, "--", ".", cwd=root)
    except RuntimeError:
        out = ""
    for line in out.splitlines():
        path, _, rest = line.partition(":")
        num, _, text = rest.partition(":")
        if any(s in path for s in SKIP_DIRS):
            continue
        m = re.search(pat, text)
        if not m:
            continue
        what = text[m.end():].strip(" :-*/#<>!").strip() or text.strip()
        found.append({"kind": m.group(1), "difficulty": MARKERS[m.group(1)],
                      "title": what[:90], "ref": f"{path}:{num}"})
    if shutil.which("gh"):
        r = subprocess.run(["gh", "issue", "list", "--state", "open", "--limit", "30",
                            "--json", "number,title,labels,body"],
                           cwd=root, capture_output=True, text=True)
        if r.returncode == 0:
            for i in json.loads(r.stdout or "[]"):
                labels = {l["name"].lower() for l in i.get("labels", [])}
                diff = ("boss" if "boss" in labels or len(i.get("body") or "") > 1500 else
                        "hard" if labels & {"enhancement", "feature"} else
                        "easy" if labels & {"good first issue", "docs", "documentation"} else
                        "normal")
                found.append({"kind": "issue", "difficulty": diff,
                              "title": i["title"][:90], "ref": f"#{i['number']}"})
    if not found:
        print("No TODO/FIXME markers or open issues found. Pick a feature you want and "
              "start it by hand: quest.py start \"<title>\" --difficulty normal")
        return
    order = {"boss": 0, "hard": 1, "normal": 2, "easy": 3}
    found.sort(key=lambda q: (order[q["difficulty"]], q["ref"]))
    if a.json:
        print(json.dumps(found[: a.limit], indent=2))
        return
    print(f"{len(found)} quest candidates in {root.name} (showing {min(a.limit, len(found))}):\n")
    for n, q in enumerate(found[: a.limit], 1):
        print(f"{n:>3}. [{q['difficulty']:<6} {BASE_XP[q['difficulty']]:>3} XP] "
              f"{q['title']}  ({q['ref']})")


def cmd_start(a, root: Path, s: Store) -> None:
    if s.data.get("active"):
        sys.exit(f"Quest already active: {s.data['active']['title']}. Finish it (done) "
                 "or drop it first.")
    try:
        head = git("rev-parse", "HEAD", cwd=root).strip()
    except RuntimeError:
        head = None
    s.data["active"] = {"title": a.title, "difficulty": a.difficulty, "ref": a.ref,
                        "started": now(), "start_commit": head, "hint": -1, "events": []}
    s.touch_day()
    s.save()
    print(f"Quest started: {a.title} [{a.difficulty}, up to {BASE_XP[a.difficulty]} XP + bonuses]")
    print("Bonuses: predict +10%, attempt before a hint +10%, test-first +20%, teach-back +20%.")


def cmd_hint(a, root: Path, s: Store) -> None:
    q = s.active()
    if a.level < 0 or a.level > 6:
        sys.exit("Hint level is 0-6.")
    if q["hint"] < 0 and "attempt" not in q["events"]:
        print("Note: no attempt was logged before this hint, so the attempt bonus is gone.")
        q["events"].append("hint-before-attempt")
    q["hint"] = max(q["hint"], a.level)
    s.save()
    print(f"Highest hint so far: level {q['hint']} -> you keep "
          f"{int(HINT_MULT[q['hint']] * 100)}% of the quest XP.")


def cmd_event(a, root: Path, s: Store) -> None:
    q = s.active()
    ev = a.name
    if ev == "attempt" and "hint-before-attempt" in q["events"]:
        print("Logged, but the attempt came after a hint, so it earns no bonus.")
    if ev not in q["events"]:
        q["events"].append(ev)
    s.touch_day()
    s.save()
    print(f"Logged: {ev}.")


def score(q: dict, ai: bool) -> tuple[int, list[str]]:
    base = BASE_XP[q["difficulty"]]
    why = [f"{q['difficulty']} quest: {base}"]
    if ai:
        return 0, why + ["AI wrote it: 0 XP (no streak loss)"]
    hint = max(q["hint"], 0)
    mult = HINT_MULT[hint]
    if q["hint"] >= 0:
        why.append(f"hint level {hint}: x{mult}")
    bonus = 0.0
    for ev in ("predict", "attempt", "test-first", "teach-back"):
        if ev in q["events"] and not (ev == "attempt" and "hint-before-attempt" in q["events"]):
            bonus += BONUS[ev]
            why.append(f"{ev}: +{int(BONUS[ev] * 100)}%")
    return round(base * mult * (1 + bonus)), why


def cmd_done(a, root: Path, s: Store) -> None:
    q = s.active()
    commits = commits_since(root, q.get("start_commit"))
    mine, ai_lines = hands_on(commits)
    ai = a.ai or q["hint"] >= 6 or (ai_lines > 0 and ai_lines >= mine)
    if not a.ai and ai_lines and not ai:
        print(f"Heads up: {ai_lines} of {mine + ai_lines} committed lines in this quest look "
              "AI-written. Your share was bigger, so it still counts.")
    xp, why = score(q, ai)
    before = s.data["xp"]
    s.data["xp"] += xp
    rec = {**q, "finished": now(), "xp": xp, "ai": ai, "note": a.note,
           "lines_mine": mine, "lines_ai": ai_lines, "commits": [c["sha"] for c in commits]}
    rec.pop("start_commit", None)
    s.data["quests"].append(rec)
    s.data["active"] = None
    s.touch_day()
    s.save()
    history({"repo": root.name, "type": "quest", "title": q["title"], "xp": xp, "ai": ai,
             "difficulty": q["difficulty"], "hint": q["hint"], "at": rec["finished"]})
    print(f"Quest complete: {q['title']}")
    print("  " + "\n  ".join(why))
    print(f"  = {xp} XP" + (f"  ({mine} lines yours, {ai_lines} AI)" if commits else
                            "  (no new commits found; commit your work to track authorship)"))
    if level_for(s.data["xp"]) > level_for(before):
        print(f"\n  LEVEL UP -> {level_for(s.data['xp'])}")
    print(f"  Streak: {streak(s.data['days'])} day(s)")


def cmd_drop(a, root: Path, s: Store) -> None:
    q = s.active()
    s.data["active"] = None
    s.save()
    print(f"Dropped: {q['title']}. No XP lost.")


def cmd_trace(a, root: Path, s: Store) -> None:
    pct = max(0, min(100, a.score))
    xp = round(TRACE_XP * pct / 100)
    s.data["xp"] += xp
    s.data["traces"].append({"at": now(), "flow": a.flow, "score": pct, "xp": xp})
    s.touch_day()
    s.save()
    history({"repo": root.name, "type": "trace", "title": a.flow or "flow", "xp": xp,
             "score": pct, "at": now()})
    print(f"Trace scored {pct}% -> {xp} XP")


def cmd_stats(a, root: Path, s: Store) -> None:
    d = s.data
    xp = d["xp"]
    lv = level_for(xp)
    nxt = xp_for_level(lv + 1)
    mine, ai = hands_on(commits_since(root, None, a.days))
    total = mine + ai
    done = [q for q in d["quests"] if not q["ai"]]
    print(f"{root.name}: level {lv}  {xp} XP  ({nxt - xp} to level {lv + 1})")
    print(f"Streak: {streak(d['days'])} day(s)   Quests: {len(done)} solo, "
          f"{len(d['quests']) - len(done)} AI-assisted   Traces: {len(d['traces'])}")
    if total:
        print(f"Hands-on, last {a.days} days: {round(100 * mine / total)}%  "
              f"({mine} lines yours, {ai} AI)")
    else:
        print(f"Hands-on, last {a.days} days: no commits yet")
    if d.get("active"):
        q = d["active"]
        print(f"Active: {q['title']} [{q['difficulty']}], hint level "
              f"{max(q['hint'], 0) if q['hint'] >= 0 else 'none'}, events: "
              f"{', '.join(e for e in q['events'] if e != 'hint-before-attempt') or 'none'}")
    if a.json:
        print(json.dumps({"repo": root.name, "xp": xp, "level": lv,
                          "streak": streak(d["days"]), "hands_on_mine": mine,
                          "hands_on_ai": ai}, indent=2))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="quest.py", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("scan"); sp.add_argument("--limit", type=int, default=15)
    sp.add_argument("--json", action="store_true")
    sp = sub.add_parser("start"); sp.add_argument("title")
    sp.add_argument("--difficulty", choices=list(BASE_XP), default="normal")
    sp.add_argument("--ref")
    sp = sub.add_parser("hint"); sp.add_argument("level", type=int)
    sp = sub.add_parser("event")
    sp.add_argument("name", choices=["predict", "attempt", "test-first", "teach-back"])
    sp = sub.add_parser("done"); sp.add_argument("--ai", action="store_true")
    sp.add_argument("--note")
    sub.add_parser("drop")
    sp = sub.add_parser("stats"); sp.add_argument("--days", type=int, default=30)
    sp.add_argument("--json", action="store_true")
    sp = sub.add_parser("trace"); sp.add_argument("score", type=int)
    sp.add_argument("--flow")
    a = p.parse_args(argv)
    root = repo_root()
    if a.cmd == "scan":
        return cmd_scan(a, root)
    s = Store(root)
    {"start": cmd_start, "hint": cmd_hint, "event": cmd_event, "done": cmd_done,
     "drop": cmd_drop, "stats": cmd_stats, "trace": cmd_trace}[a.cmd](a, root, s)


if __name__ == "__main__":
    main()
