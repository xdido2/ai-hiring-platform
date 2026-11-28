workspace "AI Hiring Platform" "Voice-first first-round screening that produces quote-verified scorecards." {


    model {
        recruiter = person "Recruiter / Hiring manager" "Publishes jobs and rubrics, reviews scorecards, makes the advance or reject decision." "Person"
        candidate = person "Candidate" "Applies with a CV and takes the spoken screening interview." "Person"

        zehn = softwareSystem "Zehnmind AI gateway" "One hosted gateway for the LLM, speech-to-text, text-to-speech, embeddings and reranking, reached with one project key. OpenAI-compatible HTTPS plus JSON-RPC. No streaming speech: STT takes whole files, TTS returns whole files. 4 concurrent calls per service per project." "External"
        sink = softwareSystem "Email / webhook sink" "Delivers interview invitations. Stretch goal." "External,Stretch"

        platform = softwareSystem "AI Hiring Platform" "Runs first-round screening interviews by voice and produces quote-verified scorecards." {

            nginx = container "Reverse proxy" "TLS, static SPA bundle, WebSocket upgrade, request body limits." "Nginx" "Edge"
            spa = container "Web app" "Recruiter portal and candidate interview room." "React + Vite + TypeScript" "Edge"

            api = container "API + WebSocket" "REST, auth and RBAC, WebSocket transport, the voice pipeline. Holds one model: Silero VAD, for barge-in and chunk boundaries." "FastAPI / uvicorn" {

                group "api/ - transport only" {
                    rest = component "api/v1" "Recruiter REST: jobs, rubrics, documents, applications, reviews, assistant." "FastAPI routers" "Edge"
                    cand = component "api/candidate" "Candidate REST. Separate module with its own response schemas, so no rubric field exists to leak." "FastAPI routers" "Edge"
                    ws = component "api/ws/interview" "WebSocket endpoint: parses frames, authenticates, streams events. Owns no state." "FastAPI WebSocket" "Edge"
                }

                group "security/ + deps.py" {
                    rbac = component "Principal and role guards" "JWT, invite-token resolution, the RBAC matrix. Every request crosses it." "Python" "Guard"
                }

                group "services/ - use cases" {
                    jobsvc = component "jobs / applications" "Lifecycle and stage transitions." "Python" "Service"
                    ingest = component "ingestion" "Parse, sanitize, chunk, enqueue embedding." "Python" "Service"
                    retr = component "retrieval" "Hybrid search plus rerank." "Python" "Service"
                    sess = component "interview_session" "Start, resume and end. Idempotency and the concurrency cap." "Python" "Service"
                    grade = component "grading" "Enqueues grading runs and reads them back." "Python" "Service"
                    vpipe = component "voice_pipeline" "Closes chunks at pauses and uploads them while the candidate talks; joins the turn transcript; cuts the LLM stream at sentence ends and queues TTS; cancels all three on barge-in." "Python asyncio" "Service"
                }

                group "domain/ - pure Python, imports nothing external" {
                    machine = component "interview/machine" "Legal transitions, turn and time budget." "Pure Python" "Domain"
                    policy = component "interview/policy" "Chooses the next question from criterion coverage." "Pure Python" "Domain"
                    scoring = component "rubric/scoring" "Deterministic criterion to score." "Pure Python" "Domain"
                    ev = component "rubric/evidence" "Quote and timestamp validation, on apostrophe-folded text." "Pure Python" "Domain"
                    sanit = component "documents/sanitation" "Neutralizes instructions injected into candidate documents." "Pure Python" "Domain"
                    chunking = component "interview/chunking" "Where an audio chunk closes: chunk pause, minimum and maximum chunk length." "Pure Python" "Domain"
                    sentences = component "interview/sentences" "Where the LLM stream is cut for synthesis." "Pure Python" "Domain"
                    normalize = component "text/normalize" "Folds Uzbek apostrophe variants into one form before quote matching and keyword search." "Pure Python" "Domain"
                }

                group "graphs/ - LangGraph topology" {
                    igraph = component "interview graph" "Turn loop: question, listen, probe, advance." "LangGraph" "Infrastructure"
                    ckpt = component "checkpointer" "Postgres-backed conversation state. The only place the interview lives." "langgraph-checkpoint-postgres" "Infrastructure"
                }

                group "repositories/" {
                    repos = component "One module per aggregate" "SQL and transaction boundaries." "SQLAlchemy" "Infrastructure"
                }

                group "adapters/ - interface + real + fake" {
                    allm = component "llm adapter" "Chat completions streamed over SSE, json_schema output; records the model that answered. Recorded-fixture fake." "httpx" "Infrastructure"
                    astt = component "stt adapter" "Uploads one pause-bounded chunk; returns words with timings and probabilities." "httpx" "Infrastructure"
                    atts = component "tts adapter" "Synthesizes one sentence to PCM." "httpx" "Infrastructure"
                    avad = component "vad adapter" "Silero VAD, ONNX, in-process. Speech onset, chunk pauses, end-of-turn window, barge-in detection." "onnxruntime" "Infrastructure"
                    aemb = component "embeddings adapter" "Texts to 1024-dim vectors, BGE-M3 on the gateway, many texts per call." "httpx" "Infrastructure"
                    arer = component "reranker adapter" "Qwen3-Reranker-4B on the gateway: a 0-1 relevance score per hit." "httpx" "Infrastructure"
                    agw = component "gateway client + limiter" "One HTTP client for the gateway: key, timeouts, error body, X-Request-Id. Redis-backed slots per pool (stt, tts, llm); live turns first, then the assistant, then the worker." "httpx + Redis" "Infrastructure"
                    asto = component "storage adapter" "Presigned object PUT and GET." "MinIO S3 client" "Infrastructure"
                }
            }

            worker = container "Background worker" "Ingestion, embedding, grading and recording finalize. Holds no models: embeds, reranks and prompts through the gateway." "ARQ"
            migrate = container "Migrations" "Runs to completion and gates API startup." "Alembic"

            pg = container "PostgreSQL + pgvector" "Domain tables, 1024-dim chunk embeddings, LangGraph checkpoints." "PostgreSQL 17" "Database"
            redis = container "Redis" "ARQ queue, session locks, the concurrency semaphore, gateway slot counters." "Redis 7" "Database"
            minio = container "MinIO" "CVs, reference documents, turn audio, session recordings." "MinIO" "Database"
        }

        # --- Level 1: system context -------------------------------------
        recruiter -> platform "Manages jobs, rubrics and reference docs; reviews audio, transcript and scores" "HTTPS"
        candidate -> platform "Uploads a CV; speaks through the interview room" "HTTPS + WebSocket"
        platform -> zehn "Audio chunks for transcription, prompts for questions, grading and assistant answers, sentences for synthesis, texts to embed and rerank" "HTTPS/JSON, SSE"
        platform -> sink "Sends invite links" "SMTP / HTTPS" "Stretch"

        # --- Level 2: containers -----------------------------------------
        recruiter -> nginx "Uses the recruiter portal" "HTTPS"
        candidate -> nginx "Joins the interview room" "HTTPS + WSS"
        nginx -> spa "Serves the compiled bundle" "HTTPS"
        spa -> nginx "JSON requests; audio frames" "HTTPS + WSS"
        nginx -> api "Proxies /api and /ws" "proxy_pass"

        api -> pg "Reads and writes domain tables" "SQL / psycopg"
        api -> redis "Enqueues jobs, takes session locks and gateway slots" "RESP"
        api -> minio "Issues presigned PUT and GET" "S3 API"
        api -> zehn "Audio chunks while the candidate speaks; turn prompts with the reply streamed back; one sentence at a time for synthesis; query embeddings and reranking" "HTTPS, SSE"

        worker -> pg "Writes chunks, scores and evidence" "SQL"
        worker -> redis "Consumes the job queue; takes gateway slots" "RESP"
        worker -> minio "Reads documents, writes recordings" "S3 API"
        worker -> zehn "Grading and assistant prompts; batched chunk embeddings; reranking; whole-turn re-transcription; spoken assistant answers" "HTTPS"

        migrate -> pg "Applies DDL and gates startup" "Alembic"

        # --- Level 3: components inside the API ---------------------------
        rest -> rbac "Resolves the principal"
        cand -> rbac "Resolves the invite token"
        ws -> rbac "Authenticates the socket"

        rbac -> jobsvc "Authorized call"
        rbac -> ingest "Authorized call"
        rbac -> sess "Authorized call"
        rbac -> grade "Authorized call"
        rest -> retr "Assistant and search queries"

        sess -> machine "Checks the transition is legal"
        sess -> policy "Asks for the next criterion"
        sess -> igraph "Starts or resumes the turn loop"
        igraph -> ckpt "Persists state after every turn"
        igraph -> policy "Picks the next question"
        igraph -> allm "Streams the next question"

        ingest -> sanit "Strips injected instructions"
        ingest -> aemb "Batches chunks for embedding"
        ingest -> normalize "Folds apostrophes before indexing"
        ingest -> asto "Reads the uploaded object"
        retr -> aemb "Embeds the query"
        retr -> arer "Reorders the hits"
        retr -> normalize "Folds apostrophes in the keyword query"
        grade -> scoring "Applies the deterministic scale"
        grade -> ev "Verifies each quote"
        grade -> normalize "Folds quote and transcript before matching"

        ws -> vpipe "Audio frames in; interviewer audio and turn events out"
        vpipe -> avad "Frames in; speech onset, pauses, end of turn and barge-in out"
        vpipe -> chunking "Decides where a chunk closes"
        vpipe -> astt "Uploads each closed chunk while the candidate talks"
        vpipe -> sess "Hands over the turn transcript; receives the reply stream"
        vpipe -> sentences "Finds sentence ends in the reply stream"
        vpipe -> atts "Synthesizes one sentence at a time"
        vpipe -> asto "Appends the turn audio segment"

        jobsvc -> repos "Reads and writes"
        ingest -> repos "Reads and writes"
        sess -> repos "Reads and writes"
        grade -> repos "Reads and writes"
        retr -> repos "Hybrid search query"
        ckpt -> repos "Checkpoint rows"

        repos -> pg "Transaction boundary" "SQL / psycopg"
        asto -> minio "Presigned PUT and GET" "S3 API"
        allm -> agw "Takes an llm slot, streams the completion"
        astt -> agw "Takes an stt slot, uploads the chunk"
        atts -> agw "Takes a tts slot, sends the sentence"
        aemb -> agw "Takes an llm slot, sends a batch"
        arer -> agw "Takes an llm slot, sends query and hits"
        agw -> redis "Slot counters per pool" "RESP"
        agw -> zehn "Every AI call, one project key" "HTTPS, SSE"
    }

    views {
        systemContext platform "SystemContext" "Level 1. Who uses the system and what it depends on. One hosted AI gateway; only VAD runs inside the box." {
            include *
            autoLayout tb 300 300
        }

        container platform "Containers" "Level 2. Four processes and three stores, one docker compose stack on one host, plus the hosted AI gateway." {
            include *
            autoLayout tb 300 250
        }

        component api "ApiComponents" "Level 3. Inside the API process. Arrows run one way: api to services to domain, repositories and adapters." {
            include *
            autoLayout tb 300 200
        }

        styles {
            element "Person" {
                shape Person
                background #1f6feb
                stroke #0b3d91
                color #ffffff
            }
            element "Software System" {
                background #0b5fff
                stroke #06327d
                color #ffffff
            }
            element "Container" {
                background #0b5fff
                stroke #06327d
                color #ffffff
            }
            element "Component" {
                background #0b5fff
                stroke #06327d
                color #ffffff
            }
            element "External" {
                background #6e7781
                stroke #424a53
                color #ffffff
            }
            element "Stretch" {
                opacity 60
                border dashed
            }
            element "Database" {
                shape Cylinder
                background #2d9d78
                stroke #176b50
                color #ffffff
            }
            element "Edge" {
                background #1f6feb
                stroke #0b3d91
                color #ffffff
            }
            element "Guard" {
                background #bf4b00
                stroke #8a3600
                color #ffffff
            }
            element "Service" {
                background #0b5fff
                stroke #06327d
                color #ffffff
            }
            element "Domain" {
                background #8250df
                stroke #4c2889
                color #ffffff
            }
            element "Infrastructure" {
                background #2d9d78
                stroke #176b50
                color #ffffff
            }
            relationship "Relationship" {
                dashed false
                color #424a53
            }
            relationship "Stretch" {
                dashed true
            }
        }
    }
}
