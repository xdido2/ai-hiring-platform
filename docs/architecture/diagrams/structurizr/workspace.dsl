workspace "AI Hiring Platform" "Voice-first first-round screening that produces quote-verified scorecards." {


    model {
        recruiter = person "Recruiter / Hiring manager" "Publishes jobs and rubrics, reviews scorecards, makes the advance or reject decision." "Person"
        candidate = person "Candidate" "Applies with a CV and takes the spoken screening interview." "Person"

        llm = softwareSystem "LLM provider" "Interview turns, grading and recruiter-assistant answers. Hosted API, reached only through a provider interface." "External"
        sink = softwareSystem "Email / webhook sink" "Delivers interview invitations. Stretch goal." "External,Stretch"

        platform = softwareSystem "AI Hiring Platform" "Runs first-round screening interviews by voice and produces quote-verified scorecards." {

            nginx = container "Reverse proxy" "TLS, static SPA bundle, WebSocket upgrade, request body limits." "Nginx" "Edge"
            spa = container "Web app" "Recruiter portal and candidate interview room." "React + Vite + TypeScript" "Edge"

            api = container "API + WebSocket" "REST, auth and RBAC, WebSocket transport. Holds no AI models." "FastAPI / uvicorn" {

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
                }

                group "domain/ - pure Python, imports nothing external" {
                    machine = component "interview/machine" "Legal transitions, turn and time budget." "Pure Python" "Domain"
                    policy = component "interview/policy" "Chooses the next question from criterion coverage." "Pure Python" "Domain"
                    scoring = component "rubric/scoring" "Deterministic criterion to score." "Pure Python" "Domain"
                    ev = component "rubric/evidence" "Quote and timestamp validation." "Pure Python" "Domain"
                    sanit = component "documents/sanitation" "Neutralizes instructions injected into candidate documents." "Pure Python" "Domain"
                }

                group "graphs/ - LangGraph topology" {
                    igraph = component "interview graph" "Turn loop: question, listen, probe, advance." "LangGraph" "Infrastructure"
                    ckpt = component "checkpointer" "Postgres-backed conversation state. The only place the interview lives." "langgraph-checkpoint-postgres" "Infrastructure"
                }

                group "repositories/" {
                    repos = component "One module per aggregate" "SQL and transaction boundaries." "SQLAlchemy" "Infrastructure"
                }

                group "adapters/ - interface + real + fake" {
                    allm = component "llm adapter" "Provider interface with a recorded-fixture fake." "httpx" "Infrastructure"
                    astt = component "stt adapter" "Speech-to-text, delegated to the speech process." "Redis streams" "Infrastructure"
                    atts = component "tts adapter" "Text-to-speech, delegated to the speech process." "Redis streams" "Infrastructure"
                    aemb = component "embeddings adapter" "Text to 768-dim vector." "Python" "Infrastructure"
                    arer = component "reranker adapter" "Cross-encoder reorder of hybrid-search hits." "Python" "Infrastructure"
                    asto = component "storage adapter" "Presigned object PUT and GET." "MinIO S3 client" "Infrastructure"
                }
            }

            worker = container "Background worker" "Ingestion, embedding, grading and recording finalize. Holds the embedder and the reranker." "ARQ"
            speech = container "Speech process" "VAD, STT and TTS inference. One owner of the models, bounded concurrency." "Python"
            migrate = container "Migrations" "Runs to completion and gates API startup." "Alembic"

            pg = container "PostgreSQL + pgvector" "Domain tables, chunk embeddings, LangGraph checkpoints." "PostgreSQL 16" "Database"
            redis = container "Redis" "ARQ queue, session locks, the concurrency semaphore." "Redis 7" "Database"
            minio = container "MinIO" "CVs, reference documents, turn audio, session recordings, model files." "MinIO" "Database"
        }

        # --- Level 1: system context -------------------------------------
        recruiter -> platform "Manages jobs, rubrics and reference docs; reviews audio, transcript and scores" "HTTPS"
        candidate -> platform "Uploads a CV; speaks through the interview room" "HTTPS + WebSocket"
        platform -> llm "Prompts for questions, grading and assistant answers" "HTTPS/JSON"
        platform -> sink "Sends invite links" "SMTP / HTTPS" "Stretch"

        # --- Level 2: containers -----------------------------------------
        recruiter -> nginx "Uses the recruiter portal" "HTTPS"
        candidate -> nginx "Joins the interview room" "HTTPS + WSS"
        nginx -> spa "Serves the compiled bundle" "HTTPS"
        spa -> nginx "JSON requests; audio frames" "HTTPS + WSS"
        nginx -> api "Proxies /api and /ws" "proxy_pass"

        api -> pg "Reads and writes domain tables" "SQL / asyncpg"
        api -> redis "Enqueues jobs, takes session locks" "RESP"
        api -> minio "Issues presigned PUT and GET" "S3 API"
        api -> speech "Audio frames in, synthesized speech out" "Redis streams"
        api -> llm "Interview turn prompts, in-request" "HTTPS/JSON"

        worker -> pg "Writes chunks, scores and evidence" "SQL"
        worker -> redis "Consumes the job queue" "RESP"
        worker -> minio "Reads documents, writes recordings" "S3 API"
        worker -> speech "Re-transcribes stored audio" "Redis streams"
        worker -> llm "Grading and assistant prompts" "HTTPS/JSON"

        speech -> minio "Reads model files" "S3 API, read-only"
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
        igraph -> allm "Generates the question"

        ingest -> sanit "Strips injected instructions"
        ingest -> aemb "Enqueues embedding"
        ingest -> asto "Reads the uploaded object"
        retr -> aemb "Embeds the query"
        retr -> arer "Reorders the hits"
        grade -> scoring "Applies the deterministic scale"
        grade -> ev "Verifies each quote"

        ws -> astt "Audio frames in, transcript out"
        ws -> atts "Text in, audio chunks out"

        jobsvc -> repos "Reads and writes"
        ingest -> repos "Reads and writes"
        sess -> repos "Reads and writes"
        grade -> repos "Reads and writes"
        retr -> repos "Hybrid search query"
        ckpt -> repos "Checkpoint rows"

        repos -> pg "Transaction boundary" "SQL / asyncpg"
        asto -> minio "Presigned PUT and GET" "S3 API"
        allm -> llm "Prompt and completion" "HTTPS/JSON"
        astt -> speech "Transcription request" "Redis streams"
        atts -> speech "Synthesis request" "Redis streams"
    }

    views {
        systemContext platform "SystemContext" "Level 1. Who uses the system and what it depends on. Speech is absent on purpose: STT, TTS and VAD run locally, inside the box." {
            include *
            autoLayout tb 300 300
        }

        container platform "Containers" "Level 2. Five processes and three stores, one docker compose stack on one host." {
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
