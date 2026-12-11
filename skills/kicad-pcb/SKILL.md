---
name: kicad-pcb
description: Orchestrates KiCad PCB layout from a board (and optional schematic) to a graded, rendered result, using kicad-happy for ERC/analysis/fab gate and KiCadRoutingTools skills for placement, routing and review. Use for "lay out / place and route / review this KiCad board".
---

# KiCad PCB layout

Deterministic steps are `scripts/route_pipeline.py` (run with `<repo>/.venv/bin/python`). Agent steps are the KiCadRoutingTools skills, exposed through `skills.customDirectories`.

1. `route_pipeline.py prep <board.kicad_pcb> --run-dir wk/<run>`
   Copies the board with its `.kicad_pro`, runs `kicad-cli sch erc` when a schematic sits beside it, and runs the kicad-happy analyzers. Exit 1 = ERC violations: stop and fix the schematic, or record each waiver in `wk/<run>/run.jsonl`.
2. `/plan-pcb-placement full wk/<run>/input.kicad_pcb`
   Interactive: it asks about locks, whose rules apply, EMC limits and enclosure. Answer from the user, never guess. Work in `wk/<run>/` (it writes `s<N>.kicad_pcb` placed boards and `final.kicad_pcb`).
   `final.kicad_pcb` SHOULD be a copy of the unrouted seed `s<N>.kicad_pcb` (use `copy_board.py`). The routing skill (§3.8 of plan-pcb-placement) runs on `final.kicad_pcb`.
   If you route by hand instead, run `autoroute.py` on the placed, UNROUTED board (`s<N>.kicad_pcb`), not on `s<N>_fast.kicad_pcb`, which already holds the judging route and corrupts every `--baseline` check.
3. `/review-routed-board <routed board>`
4. `route_pipeline.py finish <routed board> --run-dir wk/<run> --baseline <placed unrouted board> --whose-rules <stock|users-own> [--intent wk/<run>/intent.json] [--min-track-width/--min-via-diameter/--min-via-drill from Board Setup]`
   Runs `check_complete` and its `--authored-from` form (the authored form gates only on `users-own`, where exit 5 UNSOUND fails; on `stock` it is reported), `check_connected`, `check_drc --baseline`, `board_score`, the kicad-happy fab gate (only if a schematic was analyzed) and `kicad-cli pcb render`. Writes `metrics.json` (verdict, blocking, unrouted, vias, copper_mm, ungraded) and `review.png`. Exit 0 only if every gating check exits 0; `metrics.json` records `whose_rules` and which check_complete form gated. `finish` refuses a `--baseline` with more routed copper (segments, arcs, or vias) than `input.kicad_pcb`.

If step 3 or 4 fails, fix and repeat from step 2; stop after 3 rounds and report. Report metrics and the `ungraded` list, not just "DRC clean"; present `review.png` for human review.

Everything here lives in `wk/<run>/`; the original board is never modified.

## Setup (already done on this machine)
- `.venv` with `vendor/KiCadRoutingTools/requirements.txt` plus `kicad-python`; Rust router via `vendor/KiCadRoutingTools/build_router.py`.
- `~/.omp/agent/config.yml`: `skills.customDirectories` lists `vendor/KiCadRoutingTools/.claude/skills` and `<repo>/skills`.
- kicad-happy installed via `/marketplace` (`aklofas/kicad-happy`).
- Everything above is reproduced on a fresh machine by `./bootstrap.sh`.

## Known limits
- The fab gate needs a schematic; boards without one skip it (logged).
- No stackup means impedance and return-path checks are ungraded.
- Placement takes minutes; a `-p` child session cannot answer its questions, so run it in the live session.
