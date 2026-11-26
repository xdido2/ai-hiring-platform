#!/usr/bin/env bash
# Regenerates the Mermaid blocks in c4.md from structurizr/workspace.dsl.
#
# workspace.dsl is the single source of truth for the C4 model. The Mermaid in
# c4.md is generated so the diagrams still render on GitHub; never edit those
# blocks by hand, they are overwritten.
#
# Requires the structurizr MCP server on :3000 (see diagrams/README.md):
#   docker run -d --name structurizr-mcp -p 3000:3000 -e PORT=3000 \
#     structurizr/mcp -dsl -mermaid -plantuml
set -euo pipefail

cd "$(dirname "$0")/.."
DSL=structurizr/workspace.dsl
TARGET=c4.md
URL=${STRUCTURIZR_MCP_URL:-http://localhost:3000/mcp}
VIEWS=(SystemContext Containers ApiComponents)

command -v jq >/dev/null || { echo "jq is required" >&2; exit 1; }
curl -sf -o /dev/null --max-time 5 -X POST "$URL" \
  -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
  --data '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"export-diagrams","version":"1"}}}' \
  || { echo "structurizr MCP server unreachable at $URL" >&2; exit 1; }

tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT

for view in "${VIEWS[@]}"; do
  jq -n --rawfile dsl "$DSL" --arg v "$view" \
    '{jsonrpc:"2.0",id:2,method:"tools/call",
      params:{name:"export-mermaid",arguments:{dsl:$dsl,viewKey:$v}}}' > "$tmp/req.json"

  curl -s -X POST "$URL" -H 'Content-Type: application/json' \
    -H 'Accept: application/json, text/event-stream' --data @"$tmp/req.json" \
  | jq -r 'if .result then (.result.content[0].text | fromjson | .definition)
           else "ERROR: " + (.error.message // tostring) end' > "$tmp/$view.mmd"

  if head -1 "$tmp/$view.mmd" | grep -q '^ERROR:'; then
    cat "$tmp/$view.mmd" >&2; exit 1
  fi
  echo "exported $view ($(wc -l < "$tmp/$view.mmd") lines)"
done

python3 - "$TARGET" "$tmp" "${VIEWS[@]}" <<'PY'
import pathlib, re, sys

target, tmp, *views = sys.argv[1:]
path = pathlib.Path(target)
text = path.read_text()

for view in views:
    body = (pathlib.Path(tmp) / f"{view}.mmd").read_text().strip()
    begin, end = f"<!-- BEGIN GENERATED: {view} -->", f"<!-- END GENERATED: {view} -->"
    block = f"{begin}\n\n```mermaid\n{body}\n```\n\n{end}"
    pattern = re.compile(re.escape(begin) + r".*?" + re.escape(end), re.DOTALL)
    if not pattern.search(text):
        sys.exit(f"marker pair for {view} not found in {target}")
    text = pattern.sub(lambda _: block, text)

path.write_text(text)
print(f"updated {target}")
PY
