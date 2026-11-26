# ADR-0010: Structurizr DSL for the C4 model, DBML for the schema

- **Date:** 2026-11-26
- **Status:** accepted

## Context

Phase 2 produced four diagram documents — C4, ERD, sequences, LangGraph — as
hand-written Mermaid inside Markdown. That worked while each diagram was being
drafted and stops working now, for one structural reason: **Mermaid has no
model.** Every diagram is an independent drawing. The `api` box in the Container
diagram and the `api/` boxes in the Component diagram are unrelated strings that
happen to look alike, and `interview_sessions` in the ERD is a different object
in each of the four views that mention it.

Everything the diagrams are supposed to guarantee is therefore enforced by
eyesight. [diagrams/README.md](../diagrams/README.md) lists six consistency
rules between the documents; not one of them can be checked by a tool. The ERD
restates roughly 250 column definitions across four views, and the moment a
column type changes, four places have to change with it or the document starts
lying.

The cost is about to rise rather than fall. The schema is the input to the
Alembic migrations in `backend/`, and the C4 Component diagram is the input to
`code-layout.md`. Both are about to be implemented, so divergence between
drawing and code stops being cosmetic.

What is *not* a problem: Mermaid renders on GitHub, which is where the team lead
reads these documents. Any replacement has to keep that.

## Options considered

### Option A — keep hand-written Mermaid
Zero new tooling, renders on GitHub, diffs cleanly. Consistency between levels
stays a review-time promise, and the ERD keeps four copies of every column.

### Option B — Structurizr DSL for C4, DBML for the schema
Two text formats, each with a parser. Structurizr defines the model once and
derives Context, Container and Component as *views* of it; DBML defines tables
once and compiles to PostgreSQL DDL with `dbml2sql`. Both are plain text under
review. Neither renders on GitHub natively, so each needs a generation step that
writes Mermaid back into the Markdown.

### Option C — a drawing tool (draw.io, Excalidraw)
Best-looking output, fastest for a one-off. Binary or XML blobs that do not
diff, no validation, and regenerating after a rename is manual work. Rejected
on the same grounds as any binary artefact in a repository that is graded on
reviewability.

### Option D — PlantUML with the C4-PlantUML macros
Text, renders to images, widely known. Has the same gap as Mermaid: the macros
produce a picture per file, not a model, so cross-level consistency is still
unchecked. It also needs a Java renderer to produce anything GitHub can show.

## Decision

Option B.

- [diagrams/structurizr/workspace.dsl](../diagrams/structurizr/workspace.dsl) is
  the single source of truth for the C4 model: 2 people, 3 systems, 9
  containers, 23 components, and every relationship between them, defined once
  and projected into three views.
- [diagrams/schema.dbml](../diagrams/schema.dbml) is the single source of truth
  for 18 tables, 25 enum types and 32 foreign keys.
- `diagrams/c4.md` and `diagrams/erd.md` keep all of their prose and gain
  generated Mermaid between `<!-- BEGIN GENERATED -->` markers, written by
  `tools/export-diagrams.sh` and `tools/export-erd.py`. GitHub rendering is
  preserved; the blocks are overwritten on every run.
- The generated ER diagrams carry **relationships only**. Columns exist in
  `schema.dbml` and nowhere else.
- `sequences.md` and `langgraph.md` stay hand-written Mermaid. Sequence diagrams
  and state machines are narratives, not models; there is no second place their
  content is restated, so they have nothing to gain here.

## Why not the others

**Keeping Mermaid (A)** is the strongest rejected option, because the diagrams
are already written and the defence is weeks away, not months. It loses on the
ERD specifically: the schema is about to become SQLAlchemy models and Alembic
migrations, and a 17-table schema maintained in four overlapping views will
disagree with the code within days of the first migration. A document that
disagrees with the code is worse than no document, because it is believed.

**A drawing tool (C)** would produce the best-looking artefact for the defence
slide, and that is a real argument. It is rejected because the diagrams here are
working documents that change when the code changes, and the one thing a drawing
tool cannot do is tell you it is out of date.

**PlantUML (D)** loses to Structurizr on exactly the point that motivated this
ADR: `C4_Container` and `C4_Component` macros draw two pictures, they do not
share a model, so nothing detects a container that lost its components. Its
advantage — a mature renderer — is not needed, because Mermaid output covers
GitHub.

## Consequences

**Easier.** A rename happens in one place. `validate` parses the whole model, so
a dangling reference is a tool error instead of a review miss. The schema
compiles: `dbml2sql schema.dbml --postgres` emits 18 `CREATE TABLE`s, 25
`CREATE TYPE`s and 32 foreign keys, which is a diffable check against what
Alembic actually generates. Structurizr Lite serves an interactive, zoomable
view of all three C4 levels at `localhost:8080` — worth more in a live defence
than a static image.

**Harder.** Two tools where there were none. Regenerating Mermaid needs the
Structurizr MCP server running in Docker, which is a dependency a fresh clone
does not have; `diagrams/README.md` documents the one command that starts it.
Generated Mermaid is verbose — numeric node ids and inline HTML — so the diffs
on generated blocks are noisy and should be read as "regenerated", not reviewed
line by line.

**Accepted knowingly.** DBML cannot express partial unique indexes, CHECK
constraints, generated columns or index methods — and those carry the actual
product requirements here (one live session per application, one in-flight
grading run per session, evidence shape matching its source). They stay as SQL
in `erd.md`, which means the schema's most important half is still prose. The
mitigation is that every one of them is noted on the column it applies to in
`schema.dbml`, so a reader of either file is pointed at the other.

Structurizr Lite was retired upstream during this change: `structurizr/lite` is
now a deprecation notice that prints and exits. The replacement is
`structurizr/structurizr local`, which is what the README documents. The DSL
itself is unaffected — it is an open format with several renderers — but the
viewer is a moving target worth re-checking.

## Revisit when

- A second system or a deployment topology enters scope. Structurizr handles
  both; the per-view generation script would need extending, and that is the
  moment to reconsider publishing the workspace instead of exporting Mermaid.
- The generated Mermaid stops rendering on GitHub, or the blocks grow past
  readable. Then the answer is committed SVGs plus a link to the live viewer,
  not a return to hand-drawing.
- `sequences.md` or `langgraph.md` start restating model facts — node names that
  must match the C4 model, or tables that must match the schema. At that point
  they stop being narratives and should move into the model too.
