# ADR-0013: Hosted embeddings and reranking, not local ONNX models

- **Date:** 2026-11-27
- **Status:** accepted

Supersedes the Embeddings and Reranking rows of [../stack.md](../stack.md) §4 and
the BGE-M3 and reranker rulings in [../constraints.md](../constraints.md).

## Context

The retrieval picks were made by the memory budget. `multilingual-e5-small`
(384 dim) and FlashRank won because BGE-M3 (~2.2 GB) and `bge-reranker-base`
(~1.1 GB) did not fit beside a local speech stack on 8 GB. The schema had
already drifted from that pick: `document_chunks.embedding` is `vector(768)`.

Two things moved on 2026-11-27:

- The Zehnmind gateway ([ADR-0012](0012-zehnmind-gateway-with-pause-chunked-stt-and-sentence-tts.md))
  serves both models the budget ruled out, or stronger ones: `zehn-embed` is
  **BGE-M3** (1024 dim, 8192 tokens per input, 100+ languages), and
  `zehn-rerank` is **Qwen3-Reranker-4B** (a 0-1 relevance score, 8192 tokens per
  query-document pair, an optional task `instruction`).
- **Uzbek became the primary demo language** (`Q-05`). The weakest link for
  Uzbek retrieval was the local embedder.

Measured the same day, with single calls: embedding two sentences took 0.10 s.
A Uzbek sentence and its Russian paraphrase scored a cosine of 0.66, so
cross-lingual matching works out of the box. Reranking two documents took
0.15 s, and the reranker scored the relevant one 0.96 and the irrelevant one
0.00.

The brief names BGE-M3 and BGE-Reranker among its options (§4), and it requires
Recall@k with and without reranking (§6). Both options below satisfy that.

## Options considered

### Option A — keep the local ONNX models

`multilingual-e5-small` and FlashRank in the worker, as drafted.

Costs: 220-650 MB resident in the worker, `onnxruntime` and model files in its
image, a cold load at worker start, and the weakest multilingual quality of the
three options, on the language that is now primary.

Buys: indexing works offline, costs nothing per call, and never competes with
the live interview for gateway slots.

### Option B — both hosted on the gateway

The worker calls `zehn-embed` and `zehn-rerank` behind `adapters/embedder` and
`adapters/reranker`.

Costs: network on every embed and rerank call; re-embedding becomes a billed job;
the vendor decides when the model behind `zehn-embed` changes; and both models
draw from the same 4-slot pool as the LLM.

Buys: the strongest models in the brief's own option list, no model in the
worker at all, and one vendor for every AI call.

### Option C — hosted embeddings, local reranker

Embeddings are the decision that is expensive to reverse, because changing them
means re-embedding the corpus. The reranker is swappable at any time. So spend
the network call on the embedder and keep the reranker local.

Costs: keeps `onnxruntime` and a model file in the worker for the smaller of the
two quality levers, and keeps an English-centric cross-encoder in front of
Uzbek text.

## Decision

**Option B.** Embeddings come from `zehn-embed` and reranking from `zehn-rerank`.
The worker loads no models. Silero VAD in the API is the only model the system
holds.

- `document_chunks.embedding` becomes `vector(1024)`, HNSW with
  `vector_cosine_ops`. `embedding_model` is stored as `provider:model`, and
  `embedding_version` drives re-embedding, as the schema already intends.
- **Batching:** ingestion sends many chunks in one embeddings call (an array
  `input`), never one call per chunk. That keeps its claim on the shared `llm`
  pool short.
- **Drift canary:** a fixed sentence's vector is committed as a fixture beside
  the embeddings adapter whenever `embedding_version` is bumped. At worker start
  the sentence is embedded again and compared. A cosine below 0.999 means the
  model behind the name changed (`FAIR-15`, applied to retrieval), and embedding
  stops with an alert rather than silently mixing two models in one index. A
  fixture needs no table and shows up in review.
- **Rerank `instruction`** is a fixed English task description per use, written
  by us. Candidate text and CV text are documents, never the instruction.
- **A rerank cut-off** is chosen from the eval set, since the score is a usable
  0-1 scale. Recall@k is still reported with and without reranking (`NFR-16`).

## Why not the others

**Option A**'s strongest argument is independence. Indexing never waits on a
network, never pays per call, and never takes a slot from a live interview.
Those are real, and the third is the one that would bite. It loses because the
memory argument that chose it is gone, and what remains of it is a quality
ceiling on Uzbek, the language the demo now runs in. The slot competition is
handled by batching and by the limiter in ADR-0012, which gives live turns
priority. Option A also keeps a native-wheel model stack in the worker image for
models that are worse than what the key already reaches.

**Option C** is the careful-engineer answer, and on most projects it would win.
It loses here because the local reranker's advantage is offline operation, and
the embedder in front of it is already online, so the pipeline needs the network
either way. Keeping a local reranker would keep `onnxruntime` and a model file in
the worker to save one 0.15 s call, and it would put an English-trained
cross-encoder in front of the language that matters most.

## Consequences

**Made easier**

- **The worker image carries no models**, and `onnxruntime` is needed only for
  VAD in the API. The 220-650 MB the retrieval models were budgeted at comes
  back, on top of what ADR-0011 returned. That headroom is recorded, not spent.
- **Retrieval quality on Uzbek and Russian** comes from a model built for
  them, and cross-lingual queries (a Russian question over an Uzbek transcript)
  work without translation.
- `NFR-16`'s ablation is trivial: reranking is a separate call, so "without
  reranking" means not making it.

**Made harder, and accepted knowingly**

- **Indexing needs the network.** A CV uploaded while the gateway is down stays
  `pending` and is retried by the worker; it does not fail. The test suite is
  unaffected: the fake embedder returns deterministic 1024-dim vectors
  (`FR-H-04`).
- **CV and document text now leave the host for embedding**, all of it rather
  than the chunks that reach a grading prompt. It is the same counterparty as
  the LLM, so this is more data under the same terms, not a new processor. It
  is still another reason `Q-02` stays "synthetic candidates only" until `Q-08`
  is answered.
- **The `llm` pool is shared by three capabilities.** A large re-embed during a
  live interview would starve it without the limiter, which is why the limiter
  is a requirement and not an optimization.
- **Re-embedding is a vendor event.** When the canary trips, the corpus has to
  be embedded again. At 3-6 documents per job (`A-03`) that is minutes, not a
  migration.
- **Recruiter assistant latency** gains two network legs (embed ~0.1 s, rerank
  ~0.15 s). That is inside a text answer's budget, and it was never on the live
  interview's path.

## Revisit when

- Embedding pricing, once known (`Q-16`), makes re-embedding the corpus a cost
  that matters.
- The limiter shows live turns measurably delayed by retrieval traffic, even
  with worker batching and priority.
- A client requires that documents never leave their infrastructure. Then Option
  A returns behind the same two adapters, at a measured quality cost.
