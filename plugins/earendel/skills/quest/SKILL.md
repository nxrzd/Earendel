---
name: quest
description: "Earendel quests — turn real TODOs, FIXMEs, issues, and failing tests in the current project into quests that earn XP only for code the learner writes. Use when the learner asks for a quest, XP, their level or streak, or to gamify work in their own repo."
argument-hint: "[scan | start <task> | done | stats]"
---

# Quests

Learner's request: $ARGUMENTS

Quests make the learner's **own project** the practice ground. Every quest is a real task from their repo, and XP rewards doing it themselves. You are the quest-giver and the referee, not the player: **never write the quest's implementation**, unless the learner says "ship this", which ends the quest as AI-assisted for 0 XP.

## The scorekeeper

If you can run commands, use the `quest.py` script that ships with this workflow (`quest.py`, in this skill's base directory), run from the project root: `python3 <path>/quest.py <command>`. It keeps score in `learning/xp.json` and reads `git log` to see who wrote the code.

If you can't run it, keep score in `learning/xp.json` yourself with the same rules, or, in a chat app, show the learner the updated scoreboard as text after each step so they can keep it.

## Scoring

| Difficulty | XP | Typical source |
| --- | --- | --- |
| Easy | 50 | `TODO`, docs, good first issue |
| Normal | 100 | `FIXME`, a bug, a failing test |
| Hard | 200 | A feature or enhancement issue |
| Boss | 400 | A large issue; the learner must write tests first |

- **Hint cost:** levels 0–1 are free; 2–3 keep 75%; 4–5 keep 50%; level 6 or "ship this" makes it AI-assisted, 0 XP (no streak loss).
- **Bonuses:** committed prediction +10%, attempt before the first hint +10%, test written first +20%, teach-back passed +20%.
- **Authorship:** at `done`, commits since the quest started are checked. Commits with an AI co-author trailer (Claude, Copilot, Codex, Gemini…) or `[ai]` in the subject count as AI. If AI lines are the majority, the quest scores 0.
- **Level** n starts at 50 × (n−1)² XP. **Streak** counts days with any quest step or trace round.

## Steps

1. **Scan.** Run `scan` (or search the code for TODO/FIXME and list open issues yourself). Offer **three** quests of different difficulty, each with its file or issue and XP. If nothing turns up, ask what they want to build next and size it with them.
2. **Start.** When they pick one, run `start "<title>" --difficulty <d> --ref <file:line or #issue>`. Restate the goal in one sentence and the definition of done (a test that should pass, a behaviour to see). For a Boss, ask for the tests first and log `event test-first` once they exist.
3. **Predict and attempt.** Ask what they plan to change and what they expect to happen. Log `event predict` when they commit to a concrete prediction, and `event attempt` when they have written or run something themselves.
4. **Help through the ladder.** When stuck, use `/earendel:hint`, `/earendel:debug`, or `/earendel:test` as normal. After each hint, run `hint <level>` with the level you gave. Tell them the XP cost before climbing to level 2, 4, or 6.
5. **Verify.** Ask them to run the tests or show the behaviour. Do not mark done on their word alone if you can check.
6. **Teach-back.** Ask them to explain why the fix works and one case where it would break. Log `event teach-back` only if the explanation holds up; otherwise use `/earendel:explain` to repair it first.
7. **Done.** Ask them to commit, then run `done`. Read the score breakdown out plainly: what earned XP, what cost XP. Mention a level up or streak if there is one.
8. **Next.** Suggest one follow-up quest, slightly harder if they used few hints, the same size if they climbed high. If a real bug or misconception came up, offer `/earendel:autopsy` or `/earendel:log`.

`stats` shows level, XP, streak, and **Hands-on %**: lines they wrote versus AI-written lines over the last 30 days. That number is the real goal; point it out when it moves.

## Trace rounds (flowscope)

If the project uses flowscope with Predict mode, a round where the learner guesses a data flow before it plays awards up to 40 XP: run `trace <score 0-100> --flow "<name>"` with the score the panel shows. A missed hop is a good prompt for `/earendel:read`.

## Rules

- Never invent quests: every one points to a real file, line, issue, or test, or to something the learner asked for.
- Never award XP the learner didn't earn, and never edit `learning/xp.json` by hand to raise a score.
- Don't nag about points. Report the score at `start` and `done`, and the cost before an expensive hint.
