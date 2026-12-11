#!/usr/bin/env bash
# Idempotent setup for the KiCad agent tools on macOS + omp.
set -euo pipefail
REPO="$(cd "$(dirname "$0")" && pwd)"
CFG="${OMP_CONFIG:-$HOME/.omp/agent/config.yml}"
MCP="${OMP_MCP:-$HOME/.omp/agent/mcp.json}"
AGENTS="${OMP_AGENTS:-$HOME/.omp/agent/agents}"
KRT="$REPO/vendor/KiCadRoutingTools"
SPICE_REV=497d4f97931b064691f5e63218c8d515987c4dee

brew bundle --file="$REPO/Brewfile"
git -C "$REPO" submodule update --init --recursive

[ -x "$REPO/.venv/bin/python" ] || "$(brew --prefix python@3.13)/bin/python3.13" -m venv "$REPO/.venv"
PIP_USER=0 "$REPO/.venv/bin/python" -m pip install -q -r "$KRT/requirements.txt" kicad-python==0.9.3
(cd "$KRT" && "$REPO/.venv/bin/python" build_router.py)

# omp skill dirs (created if absent)
mkdir -p "$(dirname "$CFG")"; touch "$CFG"
add_dir() {
  grep -qF "$1" "$CFG" && return 0
  if grep -q '^  customDirectories:' "$CFG"; then anchor='  customDirectories:'
  elif grep -q '^skills:' "$CFG"; then printf '%s\n' '  customDirectories:' > "$CFG.ins"; sed -i '' '/^skills:/r '"$CFG.ins" "$CFG"; rm "$CFG.ins"; anchor='  customDirectories:'
  else printf 'skills:\n  customDirectories:\n' >> "$CFG"; anchor='  customDirectories:'
  fi
  sed -i '' "/^$anchor/a\\
    - \"$1\"
" "$CFG"
}
add_dir "$KRT/.claude/skills"
add_dir "$REPO/skills"

mkdir -p "$AGENTS"
ln -sf "$REPO/agents/pcb-planner.md" "$AGENTS/pcb-planner.md"

# spice MCP: ltspice-mcp pinned, ngspice
[ -f "$MCP" ] || echo '{"mcpServers":{}}' > "$MCP"
jq --arg uvx "$(command -v uvx)" --arg rev "$SPICE_REV" --arg store "$HOME/.local/state/ltspice-mcp/store" \
  '.mcpServers.spice //= {type:"stdio",command:$uvx,args:["--python","3.13","--from",("git+https://github.com/cognitohazard/ltspice-mcp@"+$rev),"ltspice-mcp"],env:{LTSPICE_MCP_SIMULATOR:"ngspice",LTSPICE_MCP_WRITE_CONFIG:"false",LTSPICE_MCP_STORE_DIR:$store}}' \
  "$MCP" > "$MCP.tmp" && mv "$MCP.tmp" "$MCP"

# kicad-happy plugin: route_pipeline.py prep/finish need it
omp plugin marketplace list 2>/dev/null | grep -q kicad-happy || omp plugin marketplace add aklofas/kicad-happy
omp plugin list 2>/dev/null | grep -q 'kicad-happy@' || omp plugin install kicad-happy@kicad-happy
omp plugin list 2>/dev/null | grep -q 'kicad-happy@' || { echo "kicad-happy not installed" >&2; exit 1; }
echo "done; restart omp"
