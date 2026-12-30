#!/usr/bin/env bash
# The Unix makefiles write into the source tree. Give the shim its own
# build tree so it never reuses (or replaces) a terminal port's objects.
set -euo pipefail
cd "$(dirname "$0")/.."
out=build/agent
case "${1:-}" in
  --test) out=build/agent-test; export AGENT_CFLAGS="${AGENT_CFLAGS:-} -DNH_AGENT_TESTS" ;;
  "") ;;
  *) echo "Usage: $0 [--test]" >&2; exit 2 ;;
esac
mkdir -p "$out/doc"
git ls-files -z --cached --others --exclude-standard -- 'agent/*.c' 'agent/*.h' dat include nhlua src \
    sys/libnh sys/unix sys/share util win/shim win/share |
    tar -cf - --null -T - | tar -xf - -C "$out"
# Use one allowlist in both the MCP adapter and the private worker.
python3 -c 'from agent.actions import ACTIONS
for name in [*ACTIONS, "save"]:
    print(f"\"{name}\",")' > "$out/agent/commands.tmp"
if ! cmp -s "$out/agent/commands.tmp" "$out/agent/commands.inc"; then
    mv "$out/agent/commands.tmp" "$out/agent/commands.inc"
else
    rm "$out/agent/commands.tmp"
fi
cd "$out"
sh sys/unix/setup.sh sys/unix/hints/linux-agent
make -j"${JOBS:-2}" QUIETCC=1 agent
