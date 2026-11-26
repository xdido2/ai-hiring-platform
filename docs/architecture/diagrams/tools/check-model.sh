#!/usr/bin/env bash
# Checks the claims the diagram documents make, so they fail here instead of in
# review. Run before pushing a change to workspace.dsl or schema.dbml.
#
# Needs the structurizr MCP server (see README.md) and @dbml/cli.
set -uo pipefail
cd "$(dirname "$0")/.."

URL=${STRUCTURIZR_MCP_URL:-http://localhost:3000/mcp}
DSL=structurizr/workspace.dsl
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
fail=0

check() { # check <name> <condition-output> ; empty output = pass
  if [ -z "$2" ]; then printf '  ok    %s\n' "$1"
  else printf '  FAIL  %s\n        %s\n' "$1" "$2"; fail=1; fi
}

call() { # call <tool> -> stdout is the tool's text result
  jq -n --rawfile dsl "$DSL" --arg t "$1" \
    '{jsonrpc:"2.0",id:1,method:"tools/call",params:{name:$t,arguments:{dsl:$dsl}}}' > "$tmp/req.json"
  curl -s --max-time 30 -X POST "$URL" -H 'Content-Type: application/json' \
    -H 'Accept: application/json, text/event-stream' --data @"$tmp/req.json" \
  | jq -r '.result.content[0].text // ("ERROR: " + (.error.message // "no result"))'
}

echo "C4 model ($DSL)"
if ! curl -sf -o /dev/null --max-time 5 -X POST "$URL" \
     -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
     --data '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"check","version":"1"}}}'; then
  echo "  SKIP  MCP server unreachable at $URL - start it, see README.md"
  fail=1
else
  out=$(call validate)
  check "DSL parses and validates" "$([ "$out" = "OK" ] || echo "$out")"

  call parse > "$tmp/ws.json"
  if jq -e '.model' "$tmp/ws.json" >/dev/null 2>&1; then
    check "all three C4 views exist" "$(jq -r '
      ([.views.systemContextViews[]?.key] + [.views.containerViews[]?.key] + [.views.componentViews[]?.key]) as $k
      | (["SystemContext","Containers","ApiComponents"] - $k) as $missing
      | if ($missing | length) == 0 then "" else "missing views: \($missing)" end' "$tmp/ws.json")"

    # c4.md: "domain/ is a sink. Purple boxes have no outgoing arrows."
    check "no Domain component has an outgoing relationship" "$(jq -r '
      [.model.softwareSystems[].containers[]?.components[]?
       | select(.tags | test("Domain")) | select((.relationships // []) | length > 0) | .name] as $bad
      | if ($bad | length) == 0 then "" else "domain components with outgoing arrows: \($bad | join(", "))" end' "$tmp/ws.json")"

    check "every relationship is labelled" "$(jq -r '
      [.. | objects | select(has("sourceId") and has("destinationId"))
       | select((.description // "") == "")] | length as $n
      | if $n == 0 then "" else "\($n) unlabelled relationship(s)" end' "$tmp/ws.json")"

    check "every container states its technology" "$(jq -r '
      [.model.softwareSystems[].containers[]? | select((.technology // "") == "") | .name] as $bad
      | if ($bad | length) == 0 then "" else "no technology: \($bad | join(", "))" end' "$tmp/ws.json")"
  else
    check "workspace parses to JSON" "parse returned no model"
  fi
fi

echo "Schema (schema.dbml)"
if command -v dbml2sql >/dev/null; then
  dbml2sql schema.dbml --postgres > "$tmp/schema.sql" 2>&1
  check "DBML compiles to PostgreSQL DDL" "$(grep -m1 -A2 'ERROR' "$tmp/schema.sql" | tr '\n' ' ')"
  declared=$(grep -c '^Table ' schema.dbml)
  tables=$(grep -c 'CREATE TABLE' "$tmp/schema.sql")
  check "every declared table survives compilation" "$([ "$tables" = "$declared" ] || echo "declared $declared, compiled $tables")"
  notes=$(python3 tools/check-column-notes.py 2>&1 >/dev/null)
  check "every column carries a note" "$notes"
else
  echo "  SKIP  dbml2sql not installed (npm i -g @dbml/cli)"
  fail=1
fi

echo "Generated blocks"
for f in c4.md erd.md; do
  b=$(grep -c 'BEGIN GENERATED' "$f"); e=$(grep -c 'END GENERATED' "$f")
  check "$f has balanced generated markers" "$([ "$b" = "$e" ] && [ "$b" -gt 0 ] || echo "begin=$b end=$e")"
done

[ "$fail" = 0 ] && echo "all checks passed" || echo "FAILED"
exit "$fail"
