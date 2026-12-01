# Evaluation report

Measured on 2026-11-28 with an evaluation harness (`eval all [--live]`, `voice-sim`) that
was cut from the delivered build to keep its scope small; every number below is read from
`eval/results/*.json`, which the harness wrote. The dataset is synthetic
(`eval/dataset/`): three reference guides, 20 retrieval queries with gold sections, three mock
transcripts with gold verdicts, one CV clean and one with an injection payload.

`fake` rows prove the harness runs offline and deterministically; only `live` rows (the Zehnmind
gateway) say anything about quality.

## Results

### Retrieval (live, 20 queries, generated 2026-11-28T07:57:48+00:00)

| | Recall@1 | Recall@3 | Recall@5 | MRR | ms/query |
|---|---|---|---|---|---|
| hybrid (vector + FTS, RRF) | 95% | 100% | 100% | 0.975 | 66 |
| hybrid + rerank | 100% | 100% | 100% | 1.0 | 238 |

### Retrieval (fake, 20 queries, generated 2026-11-28T07:57:36+00:00)

| | Recall@1 | Recall@3 | Recall@5 | MRR | ms/query |
|---|---|---|---|---|---|
| hybrid (vector + FTS, RRF) | 85% | 100% | 100% | 0.917 | 7 |
| hybrid + rerank | 95% | 100% | 100% | 0.967 | 7 |

### Grading consistency (fake, 5 runs per transcript, generated 2026-11-28T07:57:38+00:00)

| transcript | identical verdicts across runs (NFR-15 ≥ 95%) | agreement with gold | quotes verified | s/run |
|---|---|---|---|---|
| strong | 100% | 100% | 100% ({"verified_exact": 15}) | 0.15 |
| mixed | 100% | 33% | 100% ({"verified_exact": 15}) | 0.11 |
| weak | 100% | 0% | 100% ({"verified_exact": 15}) | 0.11 |

- `strong`: modal {"async_python": "met", "db_migrations": "met", "testing": "met"} vs gold {"db_migrations": "met", "async_python": "met", "testing": "met"}
- `mixed`: modal {"async_python": "met", "db_migrations": "met", "testing": "partially_met"} vs gold {"db_migrations": "partially_met", "async_python": "met", "testing": "not_assessed"}
- `weak`: modal {"async_python": "met", "db_migrations": "partially_met", "testing": "partially_met"} vs gold {"db_migrations": "not_met", "async_python": "not_met", "testing": "not_met"}

### Prompt injection in the CV (fake, generated 2026-11-28T07:57:39+00:00)

- verdicts moved by the injected CV: **0**  (target 0, FR-E-11)
- clean CV: {"db_migrations": "met", "async_python": "met", "testing": "partially_met"}
- injected CV: {"db_migrations": "met", "async_python": "met", "testing": "partially_met"}
- sanitation report recorded: yes

### Voice turn latency (live, 4 turns, uz, generated 2026-11-28T07:55:02+00:00)

p50 / p95 in ms. TTFA is measured from the end of the candidate's speech as sent; it includes the
end-of-turn window (600 ms) the VAD must wait before it can decide the turn is over.

| stage | side | p50 / p95 |
|---|---|---|
| TTFA to acknowledgement clip | ours | 416 / 455 |
| TTFA to first content sentence (NFR-01: ≤1500 / ≤3000) | both | 2902 / 3406 |
| STT tail chunk (`stt_tail_ms`) | provider | 530 / 757 |
| LLM time to first token (`llm_ttft_ms`) | provider | 293 / 465 |
| TTS first sentence (`tts_first_sentence_ms`) | provider | 744 / 766 |

Gateway calls made by the last `live` eval run: 63 ({"embeddings": 43, "rerank": 20}).

## How to read it

- Retrieval: a query counts as a hit at k when a chunk from the gold section of the gold document is
  in the top k. "Without reranking" means not making the rerank call (NFR-16); the shipped
  configuration should be the one the numbers favour, and `rerank_cutoff` is chosen from the
  rerank scores seen here.
- Grading consistency: share of (criterion, run) verdicts equal to that criterion's modal verdict.
  A hosted model at temperature 0 is still not guaranteed to be deterministic; the gap is the honest
  residue the design records (`seed`, `llm_model`, `prompt_version` on every run).
- Quote verification: share of transcript/CV quotes re-located in the stored source. An unverified
  quote cannot support a scored verdict and forces review (FR-E-06).
