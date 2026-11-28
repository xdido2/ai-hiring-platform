# Diagrams

Phase 2 diagram sources. Everything here is plain text under review — no binary
drawings, no screenshots that go stale silently.

Two of the four documents are generated from a model; two are hand-written.
The split is deliberate and argued in
[ADR-0010](../decisions/0010-structurizr-dsl-and-dbml-for-diagrams.md): a model
pays for itself where the same facts appear in several places, and costs more
than it returns where a diagram is a one-off narrative.

## Sources of truth

| Source | Defines | Consumed by |
| --- | --- | --- |
| [structurizr/workspace.dsl](structurizr/workspace.dsl) | The whole C4 model: 2 people, 3 systems, 8 containers, 29 components, every relationship | [c4.md](c4.md), Structurizr viewer |
| [schema.dbml](schema.dbml) | 18 tables, 25 enum types, 32 foreign keys, and a note on every one of the 223 columns | [erd.md](erd.md), `dbml2sql`, dbdiagram.io |

**Never edit the Mermaid between `<!-- BEGIN GENERATED -->` and
`<!-- END GENERATED -->` markers.** It is overwritten on the next run. Edit the
model, then regenerate.

## Documents

| File | Covers | Diagrams | Source |
| --- | --- | --- | --- |
| [c4.md](c4.md) | System Context, Container, Component (inside the API process) | 3 | generated |
| [erd.md](erd.md) | Four table groups, the constraints that carry product requirements, the deletion path, indexes with the query each serves | 4 | generated |
| [sequences.md](sequences.md) | CV ingestion; session start with consent and admission control; live interview turn with barge-in; disconnect and resume; grading with the recruiter approval gate | 5 | hand-written |
| [langgraph.md](langgraph.md) | Live interview state machine; grading/verification graph; how the two meet | 3 | hand-written |

`erd.md` and `c4.md` keep their prose — the reasoning is the point of those
documents, and only the pictures are generated. The generated ER diagrams show
**relationships only**; column definitions exist in `schema.dbml` and nowhere
else.

## Tooling

### Viewing the C4 model

Structurizr serves an interactive, zoomable view of all three levels, which is
worth more in a live defence than a static image:

```sh
docker run -d --name structurizr --restart unless-stopped -p 8080:8080 \
  -v "$PWD/structurizr:/usr/local/structurizr" \
  structurizr/structurizr local
```

Then <http://localhost:8080/workspace/1/diagrams>. It re-reads `workspace.dsl`
on refresh, so editing the DSL and reloading the browser is the whole loop.

`structurizr/lite` is retired upstream — that image now prints a deprecation
notice and exits, which looks like a crash loop under `--restart`. Use
`structurizr/structurizr local` as above.

`.structurizr/` and `workspace.json` appear in this directory when the viewer
runs. Both are generated and git-ignored.

### Regenerating the diagrams

The C4 export needs the Structurizr MCP server, which also backs DSL validation
from the editor:

```sh
docker run -d --name structurizr-mcp --restart unless-stopped \
  -p 3000:3000 -e PORT=3000 structurizr/mcp -dsl -mermaid -plantuml

./tools/export-diagrams.sh     # workspace.dsl -> the Mermaid blocks in c4.md
python3 tools/export-erd.py    # schema.dbml   -> the Mermaid blocks in erd.md
```

`export-erd.py` has no dependencies beyond Python 3. `export-diagrams.sh` needs
`jq` and the MCP server; it fails loudly if the server is unreachable rather
than leaving a half-written document.

### Checking the model

```sh
./tools/check-model.sh
```

Turns the claims these documents make into pass/fail checks: the DSL validates,
all three C4 views exist, **no `Domain` component has an outgoing relationship**
(the rule the fast test suite depends on), every relationship is labelled, every
container states its technology, and every table declared in `schema.dbml` still compiles.
Run it before pushing a change to either source.

### Working with the schema

```sh
npm i -g @dbml/cli                   # once
dbml2sql schema.dbml --postgres      # 18 CREATE TABLE, 25 CREATE TYPE, 32 FK
```

The emitted DDL is a check against what Alembic generates, not a replacement
for it — migrations stay hand-written and reviewed. For a laid-out visual,
paste `schema.dbml` into <https://dbdiagram.io>.

Every column carries a note saying what it holds and which part of the backend
writes or reads it. Those compile into `COMMENT ON COLUMN` statements — 223 of
them — so the explanations reach the database itself and `\d+ users` in psql
shows them. `check-model.sh` fails if a column is added without one.

## Consistency rules between the documents

These documents are one model described four ways. The first two rules are now
enforced by the tools; the rest are still checks to run by hand when any of
them changes.

- **Checked by Structurizr.** Every relationship resolves to an element that
  exists, and an element appears in Context, Container and Component views as
  the same object. A dangling reference fails `validate` instead of surviving
  review.
- **Checked by DBML.** Every foreign key resolves to a table and column that
  exist, and `dbml2sql` refuses to compile when they do not.
- Every container in `workspace.dsl` is a process in
  [code-layout.md](../code-layout.md). Four processes plus three stores and the
  migration job, no extras — the speech process left with
  [ADR-0011](../decisions/0011-hosted-stt-and-tts-instead-of-local-inference.md),
  and since [ADR-0013](../decisions/0013-hosted-embeddings-and-reranking.md) the
  worker holds no models either.
- Every component in `workspace.dsl` is a directory under `backend/src/app/`.
  No relationship leaves a `Domain`-tagged component — that tag is what makes
  the fast test suite possible, so an outgoing arrow from one is a design
  regression, not a shortcut.
- Every arrow in a **sequence** diagram crosses one layer boundary at a time:
  `api → services → graphs/domain → adapters/repositories`. The WS endpoint
  reaches `stt`/`tts` only through `services/voice_pipeline`, the one service
  that carries bytes rather than decisions: it closes pause-bounded chunks, cuts
  the reply into sentences and cancels both on barge-in
  ([ADR-0012](../decisions/0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md)).
- Every table a sequence diagram writes to exists in `schema.dbml` with those
  columns.
- Every field in a **LangGraph** state table is either in the checkpoint or in
  a column — never both. Duplicating conversation state into our own tables is
  the one mistake that breaks resume.
- Every conditional edge in [langgraph.md](langgraph.md) names a pure predicate
  that lives in `domain/`, so it is unit-testable without the graph.

## Rendering

GitHub renders the Mermaid in all four documents inline, which is the reason
the generation step exists at all. Locally: the Markdown Preview Mermaid
Support extension in VS Code, or
`npx -y @mermaid-js/mermaid-cli -i <file>.md -o out.md` for a standalone export.
