# KiCad-Agent-Tools

omp skills + pipeline for KiCad placement/routing (wraps KiCadRoutingTools, pinned as a submodule).

## New machine
```
git clone --recurse-submodules git@github.com:waldnzwrld/KiCad-Agent-Tools.git ~/Code/KiCad-Agent-Tools
~/Code/KiCad-Agent-Tools/bootstrap.sh   # then restart omp
```
Needs Homebrew and omp. Idempotent: brew bundle (KiCad, uv, rust, ngspice, jq, python 3.13), venv + router build, omp `skills.customDirectories`, `pcb-planner` agent symlink, pinned `spice` MCP, kicad-happy plugin.

## Not covered
- `wk/` run directories and board projects (e.g. ~/Circuits/Hemispherectomy): back up separately.
- omp settings other than the entries above.
