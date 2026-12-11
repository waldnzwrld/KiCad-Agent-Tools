#!/usr/bin/env python3
"""Deterministic halves of the kicad-pcb flow; the agent runs the skills in between.

  prep   <board> --run-dir D                      copy board(+.kicad_pro), ERC, kicad-happy analysis
  finish <routed> --run-dir D --baseline <placed> --whose-rules {stock,users-own}
                                                  check_complete (+ --authored-from), check_drc, check_connected, fab gate, render, metrics.json

Each step appends one JSON line to D/run.jsonl. Exit code: prep 1 on ERC violations;
finish 1 unless the gating check_complete form(s), check_drc and check_connected all exit 0.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]  # repo root
KRT = ROOT / "vendor/KiCadRoutingTools"
PY = str(ROOT / ".venv/bin/python")
KICAD_CLI = os.environ.get("KICAD_CLI", "kicad-cli")


def kicad_happy_scripts():
    found = glob.glob(os.path.expanduser(
        "~/.omp/plugins/cache/plugins/kicad-happy___kicad-happy___*/skills/kicad/scripts"))
    return Path(max(found, key=os.path.getmtime)) if found else None


def log(run_dir, event, **data):
    with open(run_dir / "run.jsonl", "a") as f:
        f.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), "event": event, **data}) + "\n")


def run(run_dir, step, cmd, **kw):
    p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    (run_dir / "logs").mkdir(exist_ok=True)
    (run_dir / "logs" / f"{step}.log").write_text(f"$ {' '.join(map(str, cmd))}\n{p.stdout}\n{p.stderr}")
    log(run_dir, step, rc=p.returncode)
    return p


def latest(run_dir, name):
    hits = sorted((run_dir / "analysis").glob(f"*/{name}"))
    return hits[-1] if hits else None


def prep(a):
    run_dir, board = Path(a.run_dir), Path(a.board)
    run_dir.mkdir(parents=True, exist_ok=True)
    dst = run_dir / "input.kicad_pcb"
    if run(run_dir, "copy_board", [PY, KRT / "py_router/copy_board.py", board, dst]).returncode:
        return 1
    sch = Path(a.schematic) if a.schematic else board.with_suffix(".kicad_sch")
    kh = kicad_happy_scripts()
    if sch.exists():
        if run(run_dir, "erc", [KICAD_CLI, "sch", "erc", "--format", "json", "--exit-code-violations",
                                "-o", run_dir / "erc.json", sch]).returncode:
            print(f"ERC violations: {run_dir / 'erc.json'}")
            return 1
        if kh:
            run(run_dir, "analyze_schematic", [PY, kh / "analyze_schematic.py", sch, "--analysis-dir", run_dir / "analysis"])
    else:
        log(run_dir, "erc_skip", reason=f"no schematic at {sch}")
    if kh:
        cmd = [PY, kh / "analyze_pcb.py", dst, "--analysis-dir", run_dir / "analysis"]
        if s := latest(run_dir, "schematic.json"):
            cmd += ["--schematic", s]
        run(run_dir, "analyze_pcb", cmd)
    else:
        log(run_dir, "kicad_happy_skip", reason="kicad-happy not installed in omp")
    print(f"prepared {dst}")
    return 0


def finish(a):
    run_dir, board = Path(a.run_dir), Path(a.board).resolve()
    a.baseline = str(Path(a.baseline).resolve())
    run_dir.mkdir(parents=True, exist_ok=True)
    inp_path = run_dir / "input.kicad_pcb"
    base_text = Path(a.baseline).read_text()
    inp_text = inp_path.read_text() if inp_path.exists() else ""
    kinds = ("(segment", "(arc", "(via")
    base = {k: base_text.count(k) for k in kinds}
    inp = {k: inp_text.count(k) for k in kinds}
    if any(base[k] > inp[k] for k in kinds):
        print(f"--baseline {a.baseline} has routed copper beyond {inp_path}: {base} vs {inp}; pass the unrouted seed", file=sys.stderr)
        log(run_dir, "baseline_routed", baseline=a.baseline, baseline_counts=base, input_counts=inp)
        return 2

    spec = []
    if a.intent:
        spec += ["--intent", str(Path(a.intent).resolve())]
    for flag in ("min_track_width", "min_via_diameter", "min_via_drill"):
        if getattr(a, flag) is not None:
            spec += ["--" + flag.replace("_", "-"), str(getattr(a, flag))]
    cc_cmd = [PY, KRT / "check_complete.py", board, "--baseline", a.baseline, *spec]
    cc = run(run_dir, "check_complete", cc_cmd, cwd=KRT)
    # Vendor verifier.md: --authored-from gates on the user's own rules, is report-only on stock rules.
    auth = run(run_dir, "check_complete_authored", [*cc_cmd, "--authored-from", str(Path(a.authored_from or a.baseline).resolve())], cwd=KRT)
    gating = [cc] + ([auth] if a.whose_rules == "users-own" else [])
    drc = run(run_dir, "check_drc", [PY, KRT / "py_router/check_drc.py", board, "--baseline", a.baseline])
    conn = run(run_dir, "check_connected", [PY, KRT / "py_router/check_connected.py", board])
    score_json = run_dir / "score.json"
    run(run_dir, "board_score", [PY, KRT / "py_tools/board_score.py", board, "--baseline", a.baseline, "--json", score_json])

    kh = kicad_happy_scripts()
    if kh:
        cmd = [PY, kh / "analyze_pcb.py", board, "--analysis-dir", run_dir / "analysis"]
        if s := latest(run_dir, "schematic.json"):
            cmd += ["--schematic", s]
        run(run_dir, "analyze_pcb_final", cmd)
        sch_json, pcb_json = latest(run_dir, "schematic.json"), latest(run_dir, "pcb.json")
        if sch_json and pcb_json:
            gate = run(run_dir, "fab_release_gate", [PY, kh / "fab_release_gate.py", "--schematic", sch_json,
                                                     "--pcb", pcb_json, "--text"])
            (run_dir / "fab_gate.txt").write_text(gate.stdout)
        else:
            log(run_dir, "fab_release_gate_skip", reason="needs schematic.json and pcb.json")

    png = run_dir / "review.png"
    run(run_dir, "render", [KICAD_CLI, "pcb", "render", board, "-o", png])

    verdict = re.search(r"^VERDICT: (\S+)", cc.stdout, re.M)
    score = json.loads(score_json.read_text()) if score_json.exists() else {}
    metrics = {
        "board": str(board),
        "check_complete": verdict.group(1) if verdict else None,
        "whose_rules": a.whose_rules,
        "check_complete_rc": cc.returncode,
        "check_complete_authored_rc": auth.returncode,
        "check_complete_authored_gating": a.whose_rules == "users-own",
        "check_connected_rc": conn.returncode,
        "check_drc_rc": drc.returncode,
        "blocking": score.get("blocking"),
        "unrouted": score.get("components", {}).get("unrouted", {}).get("count"),
        **score.get("quality", {}),
        "ungraded": score.get("ungraded"),
        "render": str(png) if png.exists() else None,
    }
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=1))
    print(json.dumps(metrics, indent=1))
    return 0 if all(p.returncode == 0 for p in [*gating, drc, conn]) else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prep")
    p.add_argument("board")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--schematic", help="root .kicad_sch (default: beside the board)")
    f = sub.add_parser("finish")
    f.add_argument("board", help="routed board from /plan-pcb-placement full")
    f.add_argument("--run-dir", required=True)
    f.add_argument("--baseline", required=True, help="the placed, unrouted board it was routed from")
    f.add_argument("--whose-rules", choices=["stock", "users-own"], required=True,
                   help="stock: plain check_complete gates, --authored-from is reported. users-own: both gate (exit 5 UNSOUND fails)")
    f.add_argument("--authored-from", help="board whose .kicad_pro holds the user's rules (default: --baseline)")
    f.add_argument("--intent", help="floorplan intent JSON from /plan-pcb-placement")
    f.add_argument("--min-track-width", type=float)
    f.add_argument("--min-via-diameter", type=float)
    f.add_argument("--min-via-drill", type=float)
    a = ap.parse_args()
    return prep(a) if a.cmd == "prep" else finish(a)


if __name__ == "__main__":
    sys.exit(main())
