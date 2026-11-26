# ADR-0001: SQLAlchemy models with separate Pydantic schemas, not SQLModel

- **Date:** 2026-11-25
- **Status:** accepted

## Context

The ERD is drawn ([../diagrams/erd.md](../diagrams/erd.md)): 17 tables, 23
Postgres enums, partial unique indexes, CHECK constraints, a generated
`tsvector` column and a `pgvector` column. The next slice (S2, auth and RBAC)
writes the first models and the first response schemas, so the layering has to
be settled before any of it lands — retrofitting it across 17 tables later is
the expensive version.

Two forces pull in opposite directions.

The project's FastAPI conventions skill recommends SQLModel, and the duplication
it removes is real: with separate schemas, a field added to a table has to be
added again to every schema that exposes it.

Against that, one product requirement from the brief is graded directly:
*candidates must never view rubrics, internal notes, or other applicants' data*.
[../code-layout.md](../code-layout.md) rule 4 already makes `api/candidate/` a
separate module from `api/v1/` for exactly this reason. The open question was
whether the schemas those modules return are also separate from the tables.

## Options considered

### Option A — SQLAlchemy 2.x models + separate Pydantic schemas

`db/models/` holds `DeclarativeBase` classes with `Mapped[...]` annotations and
nothing else. `api/**/schemas.py` holds Pydantic models for requests and
responses, converted from ORM instances via `model_config =
ConfigDict(from_attributes=True)`. A table class is never returned from a
handler.

Cost: a response schema per aggregate per audience, maintained by hand.

### Option B — SQLModel

One class per table serves as the SQLAlchemy model, the request body and the
response model, with `table=True` on the persisted variant and plain subclasses
for the API shapes. Less code, one place to look, and the officially recommended
path.

Cost: the table class is a Pydantic model, so it is serializable by default, and
the documented pattern for API shapes is subclassing the shared base.

## Decision

**Option A.** SQLAlchemy 2.x declarative models in `db/models/`, separate
Pydantic schemas for every request and response, no class used for both.

Stated as a rule the code review can apply: *a handler's return type is never a
class from `db/models/`.*

## Why not SQLModel

The strongest case for SQLModel is that duplication is a real and recurring cost,
and that the subclassing pattern — `RubricBase`, `Rubric(table=True)`,
`RubricPublic` — does let you control what each surface exposes. Done carefully,
it reaches the same place with less typing. It is the recommended default for
good reasons, and on a CRUD-shaped product I would take it.

It loses here on two specific points.

**The failure mode is silent, and it is the graded one.** With SQLModel the
table class is already a valid response model. Returning it works, passes tests,
and renders in the browser; the bug is not a crash but a rubric field present in
a candidate's JSON payload. Safety depends on every handler remembering to
return the narrow subclass, forever, including handlers written in week three
under deadline. With separate schemas, a candidate response class has no rubric
field to leak — there is nothing to remember, and the failure mode is a type
error at the boundary instead of a data leak in production. I would rather spend
typing than spend an audit.

**SQLModel's advantage shrinks exactly where this schema lives.** Its sweet spot
is simple tables. This schema needs Postgres enums, partial unique indexes,
deferred constraint checking, a generated `tsvector`, a `pgvector` column, and
`CHECK` constraints with cross-column predicates. All of that is written in
SQLAlchemy constructs regardless — `__table_args__`, `sa_column=Column(...)`,
server defaults. The result is SQLModel classes full of SQLAlchemy escape
hatches, which keeps the risk from the first point while giving back most of the
brevity that was the reason to choose it.

A third, smaller point: validation rules differ by direction. A request schema
wants `max_turns` rejected at the edge with a 422; the table wants a `CHECK` as
the last line of defence; a response schema wants neither. One class holding all
three is one class with three jobs.

## Consequences

**Makes easy**
- The authorization boundary is structural. The RBAC test in S2 asserts a
  behaviour the type system already guarantees, rather than being the only thing
  standing between a candidate and a rubric.
- `domain/` stays clean. Pure dataclasses in `domain/` convert to and from
  schemas and models at the edges, and nothing in the domain layer inherits from
  anything that knows about SQL — which is [../code-layout.md](../code-layout.md)
  rule 1.
- Request validation, persistence constraints and response shaping each have one
  owner.

**Makes hard — accepted knowingly**
- Adding a field means touching the model, the migration, and each schema that
  exposes it. Across 17 tables this is the real recurring cost of this decision,
  and there is no mitigation that does not reintroduce the coupling.
- More files. Mitigated by keeping schemas next to the router that returns them,
  not in one `schemas.py` for the whole app.

**Forces elsewhere**
- Schemas are organised **by audience, not by table**: `JobRecruiterResponse`
  and `JobCandidateResponse` are siblings, neither deriving from the other and
  neither deriving from the table. Deriving the candidate schema from the
  recruiter one by exclusion rebuilds the leak this ADR exists to prevent — a
  field added to the parent appears in the child.
- Every response schema sets `from_attributes=True`; conversion happens in the
  handler or a thin mapper, never in `services/`.
- Ruff and the type checker are the enforcement. A handler returning a `db/models`
  class must be a type error, so handlers declare concrete return types
  ([../backend-skeleton.md](../backend-skeleton.md)).

## Revisit when

Two conditions, either one sufficient:

1. Schema duplication becomes a measurable source of bugs — fields that exist in
   the table but were forgotten in a response, found more than a couple of
   times. That is evidence the cost is landing where it was not predicted.
2. A surface appears with no candidate-facing audience at all and genuinely
   CRUD-shaped tables (an internal admin tool, say). SQLModel would be
   defensible *there* without touching this decision, but mixing both styles in
   one codebase needs its own ADR.

Not a reason to revisit: finding the typing tedious during S3.
