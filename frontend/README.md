# Frontend

Recruiter portal and candidate interview room for the AI Hiring Platform.
React 19 + Vite + TypeScript, Tailwind v4, Radix primitives, TanStack Query,
Zustand (interview room only), WaveSurfer, i18next (uz / ru / en).

Built against the backend contract in `docs/` as implemented by `backend/`
(REST `/api/v1`, `/candidate`, WebSocket protocol v1).

## Run

```bash
npm ci
npm run dev                 # http://localhost:5173, proxies /api /candidate /ws to :58000
```

The production path is the nginx image built from this folder and served by
the backend's compose file (`backend/`: `docker compose -f docker-compose.yml
-f docker-compose.fake.yml up --build`, then http://localhost:58080). The proxy config
(CSP, `/ws` upgrade, no access log for `/interview/`) lives with the backend.

Demo data through the public API only, on fake providers:

```bash
npm run seed:demo -- --api http://localhost:58000 --email recruiter@demo.uz --password <password>
```

## Check

```bash
npm run typecheck && npm run lint && npm test     # unit: reducer, playback queue, downsampler, socket, API errors
npm run e2e                                       # Playwright on the running stack, fake microphone
```

`e2e` refuses to start unless the API and worker containers run fake providers
(spend guard; `E2E_ALLOW_LIVE=1` to override on purpose). It also resets the
local per-IP rate limit counters, which repeated runs would otherwise trip.

## Layout

```
src/
  app/              router (lazy route groups), providers, staff shell
  api/              wire types and one typed module per audience
  lib/              api client, auth, i18n, ws (protocol + socket owner), audio
  components/       ui primitives, shared states and tones
  features/
    jobs/ rubrics/ documents/ candidates/ scorecard/ review-player/ assistant/ audit/
    candidate/      apply, invite, lobby, device check, consent, end screens
    interview-room/ controller, reducer, room UI, 2D interviewer avatar
```

## Interview room, in one paragraph

`controller.ts` owns one `InterviewSocket` (auth as the first frame, 4409
retry, rejoin within 120 s, 4403 renewal), one microphone (AudioWorklet,
16 kHz PCM16 in 20 ms frames, sent continuously, silence included) and one
`PlaybackQueue` (sentences scheduled back to back, `played_ms` reported,
`ended` only after `speech_end` and the last sample, instant cancel on
barge-in). `state.ts` is a pure reducer over protocol messages. The
interviewer is an SVG illustration whose lips follow the played audio
through HeadAudio (MIT), so lip-sync is language-independent.

## Contract additions

Three read endpoints were added to the backend for this UI:

- `GET /api/v1/jobs/{id}/stage-counts` -> `{stage: count}` for the pipeline tabs;
- `GET /api/v1/assistant/conversations?job_id=` -> the caller's conversations, newest first;
- `GET /api/v1/voices/{id}/preview?language=uz|ru|en` -> WAV of a fixed sentence (never caller
  text) for the job form's play button, cached per voice and language, 40 misses per user per hour.

The interviewer voice is picked from a fixed list of omnivoice's 22 built-in
speakers. The live voice catalogue, candidate side-by-side comparison and the
assistant's voice mode were cut from scope.

One existing endpoint changed shape:

- `POST /api/v1/assistant/conversations/{id}/messages` takes `{question, locale}` (`locale` is the UI
  language, used when the question's own language is unclear). Replies carry `grounding`: `cited` | `no_source` | `conversational`. The "no source" note is
  shown for `no_source` only. Citations gain the kinds `candidate_record` (links to the application) and
  `job_overview` (`job_id`, `job_title`, links to the job's candidates).

## Browsers

Desktop Chrome, Edge and Firefox. Safari is best effort (Ogg/Opus recordings,
AudioWorklet). Candidate apply and status pages work down to 375 px; the room
is desktop only (A-08).
