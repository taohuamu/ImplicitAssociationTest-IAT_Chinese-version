# Implicit Association Test (Chinese)

[简体中文](README.md) · **English**

![license](https://img.shields.io/badge/license-GPLv3-white)
![python](https://img.shields.io/badge/python-3.10%20~%203.12-white)
![psychopy](https://img.shields.io/badge/psychopy-2021%2B-white)

A ready-to-run, config-driven Chinese implementation of the Implicit Association Test (IAT) built
with Python 3 and PsychoPy, aligned with the best research practices of **Greenwald et al. (2022)**
(*Behavior Research Methods*, 54(3), 1161–1180).

All experimental materials — categories, exemplars, visual styling, instructions, response keys,
block layout, and scoring options — live in a single `config.yaml`. Changing the task never
requires editing code. It writes trial-by-trial CSV data immediately, captures a full apparatus and
config JSON snapshot for methods reporting (C1), and makes no network requests.

[User manual (Chinese)](使用说明.md) · [Design notes (Chinese)](docs/design.md) ·
[Upstream archive](upstream/README.md)

---

## Key Features (Greenwald et al., 2022)

- **Standard 7-block procedure (Appendix A / B5)**: Default `std7` layout (190 trials:
  20 / 20 / 20 / 40 / 30 / 20 / 40), practicing target categories before attribute categories with
  30 trials in Block 5. Also includes `std7_4item` (184 trials), `std7_6item` (192 trials), and
  `pilot2` (Blocks 1 & 2 only for A8 stimulus pilot testing).
- **Strict alternation & 4-trial quartet randomization (B3 / B8 / B7)**: Combined blocks randomize
  independently within every consecutive 4-trial quartet (targets on odd trials, attributes on even
  trials), mathematically guaranteeing max same-key runs ≤ 4 and temporal balance across the block.
  Paired combined blocks coordinate sampling so exemplars appear equally often across each combined task.
- **2-cell & 4-cell counterbalancing (B1 × B2)**: Supports 2-cell IDs (`T001`/`F001`, balancing
  combined-task order) and full 4-cell IDs (`TL001`/`TR001`/`FL001`/`FR001`, orthogonally balancing
  combined-task order and initial left/right category sides). D-score polarity is always aligned to
  the semantic pairing defined in `config.yaml`.
- **Dual visual distinction & clean layout (A9)**: Target labels & exemplars appear in pure white
  sans-serif (`#FFFFFF`) at the top corners; attribute labels & exemplars appear in high-contrast
  bright yellow bold KaiTi (`#FFE047`) at the bottom corners (`label_layout: split`, frameless and
  clutter-free; classic stacked `label_layout: top` also available).
- **Brief flicker-free 250 ms ITI (B4) & ~1 ms RT precision**: Category labels stay continuously lit
  within each block; stimulus onset comes from `win.flip()` (aligned with 1.5-frame ITI anticipation
  and pre-warmed CJK glyphs); post-onset responses are polled at ~1 kHz via `event.getKeys(timeStamped=True)`
  on `monotonicClock` without redundant frame flips (eliminating 16.7 ms 60 Hz frame quantization), and
  all pre-onset keypresses are discarded.
- **Built-in error penalty (Appendix A/B)**: Default `correct` mode displays a vivid red `X` and
  records latency to the correct response; optional `advance` mode supports computed penalties
  (`600` ms or `2sd`).
- **Complete scoring & psychometrics (`score.py`, Appendix B & C1–C4)**:
  - Computes D1–D6 using ordinal block pairing `(A1, B1)` / `(A2, B2)` and inclusive SDs over all
    remaining scoring trials; does not exclude by error rate by default (C2, flags > 30% in notes).
  - Reports three **C3 split-half internal consistency** estimates (raw *r* and Spearman-Brown):
    Method 5 (category × time ABBA balanced, highest precision), Method 1 (`D1a` vs `D1b`), and
    Method 2 (odd vs even), computed on independent first valid sessions when repeated sessions exist.
  - Supports multi-session administration (**B9** participant averages in `participant_averaged.csv`
    and **C4** test–retest *r*), experimenter tracking (**B11**), prior-IAT tracking (**B12**), and
    per-stimulus / per-block diagnostics (`item_stats.csv` with **A8** flags, `block_stats.csv`,
    and `report.txt`).

---

## Usage

```bash
python run.py --check-only            # Validate config + Greenwald (2022) self-check (no window)
python run.py --id T001               # 2-cell counterbalancing (T / F)
python run.py --id TL001              # 4-cell counterbalancing (TL / TR / FL / FR)
python run.py --id TL001 --session 2 --experimenter Alice --prior-iat 否
python score.py                       # Score data/ -> processed.csv, item_stats.csv, block_stats.csv, report.txt
```

On Windows, double-click `check.cmd`, `run.cmd`, `score.cmd`, or `edit.cmd`.
Requirements: Windows 10+, Python 3.10–3.12, `pip install psychopy pyyaml`.

## Development & Tests

```bash
python tests/test_core.py
python tests/test_regression.py
```

Both test suites run without PsychoPy and verify block layouts, B1–B8 randomization and
counterbalancing, A9 style parsing, D1/D3/D4 scoring accuracy, C2/C3/C4 metrics, and A8 diagnostics.

## Attribution & License

This repository localises and adapts [ianhussey/IAT](https://github.com/ianhussey/IAT)
(Ian Hussey, 2016); upstream files are preserved unmodified in [upstream/](upstream/).
Paradigm, scoring, and best practices follow Greenwald, McGhee & Schwartz (1998), Greenwald,
Nosek & Banaji (2003), and Greenwald et al. (2022).

Licensed under [GPLv3](LICENSE).
