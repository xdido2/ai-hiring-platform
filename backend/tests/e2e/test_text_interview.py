"""S8 + S9 + S10 end to end, on fake providers (FR-H-04).

A full interview by typing over one WebSocket (FR-D-12), a browser that dies
mid-interview and rejoins (FR-D-06), grading by the real worker job, a
scorecard whose every scored criterion carries a verified quote with a
timestamp (FR-E-05/06), the human decision with an audit row (FR-F-01/04),
and the idempotency of the grading job (FR-E-02).
"""

from __future__ import annotations

import time
from typing import Any

import pytest
from starlette.websockets import WebSocketDisconnect

from app.adapters.llm.fake import FakeLLM
from tests.e2e.conftest import Stack

ANSWERS = {
    "intro": "I am a backend developer with five years of experience building Python services.",
    "db": "I ran PostgreSQL schema migrations with Alembic in production and always tested the rollback first.",
    "async": "I built FastAPI services on the asyncio event loop and awaited every database call properly.",
    "cv": "At Acme I owned the FastAPI and PostgreSQL stack, including deployments and on-call duty.",
    "close": "No further questions, thank you very much for your time today.",
}


def read_until(ws: Any, kind: str, limit: int = 200) -> list[dict[str, Any]]:
    seen: list[dict[str, Any]] = []
    for _ in range(limit):
        message = ws.receive_json()
        seen.append(message)
        if message["type"] == kind:
            return seen
    raise AssertionError(f"no {kind} in {[m['type'] for m in seen]}")


def last_question(messages: list[dict[str, Any]]) -> str:
    return "".join(m["delta"] for m in messages if m["type"] == "interviewer_text")


def answer_for(question: str) -> str:
    q = question.lower()
    if "introduce" in q:
        return ANSWERS["intro"]
    if "migration" in q or "alembic" in q:
        return ANSWERS["db"]
    if "async" in q or "asyncio" in q:
        return ANSWERS["async"]
    if "cv mentions" in q:
        return ANSWERS["cv"]
    return ANSWERS["close"]


def connect(stack: Stack, session_token: str) -> Any:
    return stack.connect(session_token)


def reconnect(stack: Stack, session_token: str) -> tuple[Any, dict[str, Any]]:
    """What the browser does after a refresh: the old socket's close may not
    have reached the server yet, so 4409 means "retry shortly" (protocol.py)."""
    for _ in range(40):
        ws = stack.connect(session_token)
        try:
            return ws, ws.receive_json()
        except WebSocketDisconnect as closed:
            assert closed.code == 4409, closed.code
            time.sleep(0.1)
    raise AssertionError("could not rejoin")


def test_full_text_interview_with_resume_grading_and_decision(stack: Stack) -> None:
    recruiter = stack.seed_staff()
    job = stack.open_job(recruiter)
    application_id, invite = stack.apply_and_invite(recruiter, job["id"])

    preflight = stack.client.post("/candidate/invites/resolve", json={"token": invite}).json()
    # FR-C-07: the consent text names the recording, the transcription and the processor.
    assert "Zehnmind" in preflight["consent_text"] and "recorded" in preflight["consent_text"]
    refused = stack.client.post("/candidate/sessions", json={"token": invite, "consent": False})
    assert refused.status_code == 422
    started = stack.start(invite)
    token = started["session_token"]

    # The invite token itself cannot open the socket (FR-C-05).
    with stack.client.websocket_connect("/ws/interview") as bad:
        bad.send_json({"type": "auth", "token": invite})
        with pytest.raises(WebSocketDisconnect) as closed:
            bad.receive_json()
        assert closed.value.code == 4403

    # --- first connection: greeting, two answers, then the browser dies
    ws = connect(stack, token)
    ready = ws.receive_json()
    assert ready["type"] == "ready" and ready["resumed"] is False
    questions = [last_question(read_until(ws, "utterance_end"))]
    for _ in range(2):
        ws.send_json({"type": "text_answer", "text": answer_for(questions[-1])})
        questions.append(last_question(read_until(ws, "utterance_end")))
    ws.close()  # kill the browser mid-interview

    # --- second connection: resumed at the same question, history intact
    ws, ready = reconnect(stack, token)
    assert ready["resumed"] is True
    assert [t["speaker"] for t in ready["transcript"]].count("candidate") == 2
    repeated = last_question(read_until(ws, "utterance_end"))
    assert repeated == questions[-1], "the pending question is said again, not a new one"
    current = repeated
    for _ in range(10):
        ws.send_json({"type": "text_answer", "text": answer_for(current)})
        messages = read_until(ws, "utterance_end")
        current = last_question(messages)
        if "ended" in [m["type"] for m in messages]:
            break
        if any(m["type"] == "utterance_start" and m["kind"] == "closing" for m in messages):
            ended = ws.receive_json()
            assert ended == {"type": "ended", "reason": "completed"}
            break
    ws.close()

    headers = recruiter
    session = stack.client.get(
        f"/api/v1/applications/{application_id}/sessions", headers=headers
    ).json()[0]
    assert session["status"] == "completed" and session["end_reason"] == "completed"
    assert session["reconnect_count"] == 1
    turns = stack.client.get(f"/api/v1/sessions/{session['id']}/transcript", headers=headers).json()
    indexes = [t["turn_index"] for t in turns]
    assert indexes == list(range(len(turns))), (
        "turn indexes are contiguous: nothing lost, nothing doubled"
    )
    asked = [t["text"] for t in turns if t["speaker"] == "interviewer"]
    assert len(asked) == len(set(asked)), "no question asked twice"
    assert any(t["speaker"] == "system" and t["flags"].get("resumed") for t in turns)  # EC-N-02

    # --- grading by the real worker job
    stack.drain()
    card = stack.client.get(
        f"/api/v1/applications/{application_id}/scorecard", headers=headers
    ).json()
    run = card["run"]
    assert run is not None and run["status"] in ("succeeded", "awaiting_review"), run
    assert card["stage"] == "pending_review"  # a finished run never advances the stage (FR-F-03)
    rows = {row["code"]: row for row in run["criteria"]}
    assert set(rows) == {
        "async_python",
        "db_migrations",
        "blames_others",
    }  # FR-E-03: every criterion
    for row in rows.values():
        if row["ai_verdict"] != "not_assessed":
            verified = [
                e
                for e in row["evidence"]
                if e["verification"] != "unverified" and e["source"] == "transcript"
            ]
            assert verified and verified[0]["start_ms"] is not None, (
                row
            )  # FR-E-05 + clickable offset
    assert rows["blames_others"]["ai_verdict"] == "not_assessed"
    assert (
        run["llm_model"] == "fake-llm-1"
        and run["prompt_version"] == "grading-v2"
        and run["seed"] == 7
    )

    # --- the same job again: one run, one set of scores (FR-E-02)
    for _ in range(3):
        stack.client.post(f"/api/v1/sessions/{session['id']}/grade", headers=headers)
    stack.drain()
    again = stack.client.get(
        f"/api/v1/applications/{application_id}/scorecard", headers=headers
    ).json()["run"]
    assert again["run_id"] == run["run_id"]

    # --- the human decision (FR-F-01) and its audit row (FR-F-04)
    decision = stack.client.post(
        f"/api/v1/applications/{application_id}/decision",
        json={
            "decision": "shortlist",
            "reason": "Clear evidence on both criteria.",
            "grading_run_id": run["run_id"],
        },
        headers=headers,
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["new_stage"] == "shortlisted"
    stack.drain()  # resumes the grading graph if it was waiting for review
    final = stack.client.get(
        f"/api/v1/applications/{application_id}/scorecard", headers=headers
    ).json()
    assert final["stage"] == "shortlisted" and final["run"]["status"] == "succeeded"
    audit = stack.client.get(
        "/api/v1/audit",
        params={"entity_type": "application", "entity_id": application_id},
        headers=headers,
    ).json()
    assert any(
        a["action"] == "application.stage_changed" and a["payload"]["to"] == "shortlisted"
        for a in audit
    )
    record = stack.client.get(
        f"/api/v1/applications/{application_id}/decision-record", headers=headers
    ).json()
    assert (
        record["rubric"]["version"] == 1
        and record["transcript"]
        and record["scorecard"]
        and record["decisions"]
    )

    # --- the assistant answers with citations, scoped to what this recruiter sees
    conversation = stack.client.post(
        "/api/v1/assistant/conversations", json={"job_id": job["id"]}, headers=headers
    ).json()
    reply = stack.client.post(
        f"/api/v1/assistant/conversations/{conversation['id']}/messages",
        json={"question": "Who ran Alembic migrations in production?"},
        headers=headers,
    ).json()
    assert reply["citations"], reply
    stranger = stack.seed_staff()
    other = stack.client.post("/api/v1/assistant/conversations", json={}, headers=stranger).json()
    nothing = stack.client.post(
        f"/api/v1/assistant/conversations/{other['id']}/messages",
        json={"question": "Who ran Alembic migrations in production?"},
        headers=stranger,
    ).json()
    assert nothing["citations"] == []  # FR-G-07: another recruiter's candidates are invisible


def test_invented_quote_is_held_for_review(stack: Stack) -> None:
    # FR-E-06 / FR-E-08: an unverified quote forces needs_review and the run waits.
    def invent(data: dict[str, Any]) -> dict[str, Any]:
        return {"verdict": "met", "confidence": 0.9, "rationale": "Strong.",
                "quotes": [{"turn_index": 1, "quote": "I personally wrote the Linux kernel scheduler"}]}  # fmt: skip

    stack.providers.llm = FakeLLM(overrides={"score_criterion": invent})
    recruiter = stack.seed_staff()
    job = stack.open_job(recruiter, max_turns=2)
    application_id, invite = stack.apply_and_invite(recruiter, job["id"])
    token = stack.start(invite)["session_token"]
    ws = connect(stack, token)
    ws.receive_json()
    read_until(ws, "utterance_end")
    for text in (ANSWERS["intro"], ANSWERS["db"]):
        ws.send_json({"type": "text_answer", "text": text})
    read_until(ws, "ended")
    ws.close()
    stack.drain()
    card = stack.client.get(
        f"/api/v1/applications/{application_id}/scorecard", headers=recruiter
    ).json()
    assert card["run"]["status"] == "awaiting_review"
    for row in card["run"]["criteria"]:
        assert row["ai_verdict"] == "not_assessed"  # an invented quote cannot support a verdict
        assert row["needs_review"] is True
        assert all(e["verification"] == "unverified" for e in row["evidence"])
    assert card["stage"] == "pending_review"


def test_second_tab_is_refused_and_abort_closes_the_socket(stack: Stack) -> None:
    recruiter = stack.seed_staff()
    job = stack.open_job(recruiter)
    _application_id, invite = stack.apply_and_invite(recruiter, job["id"])
    started = stack.start(invite)
    again = stack.start(invite)  # a second click resolves the same session (FR-C-04 / resume path)
    assert again["resumed"] is True and again["session_id"] == started["session_id"]
    ws = connect(stack, started["session_token"])
    ws.receive_json()
    read_until(ws, "utterance_end")
    ws2 = connect(stack, again["session_token"])
    with pytest.raises(WebSocketDisconnect) as refused:
        ws2.receive_json()
    assert refused.value.code == 4409  # EC-N-03
    aborted = stack.client.post(
        f"/api/v1/sessions/{started['session_id']}/abort",
        json={"reason": "wrong candidate"},
        headers=recruiter,
    )
    assert aborted.status_code == 200 and aborted.json()["end_reason"] == "aborted_by_recruiter"
    ended = read_until(ws, "ended")[-1]
    assert ended["reason"] == "aborted_by_recruiter"
    ws.close()


def test_capacity_cap_refuses_cleanly(stack: Stack) -> None:
    # FR-D-13 / EC-C-01: over the cap -> 503, no session row, invite still valid.
    recruiter = stack.seed_staff()
    job = stack.open_job(recruiter)
    tokens = []
    for index in range(stack.settings.live_session_cap + 1):
        _, invite = stack.apply_and_invite(recruiter, job["id"], email=f"c{index}@example.com")
        tokens.append(invite)
    for invite in tokens[:-1]:
        stack.start(invite)
    over = stack.client.post(
        "/candidate/sessions", json={"token": tokens[-1], "consent": True, "mode": "text"}
    )
    assert over.status_code == 503 and over.headers["retry-after"]
    preflight = stack.client.post("/candidate/invites/resolve", json={"token": tokens[-1]}).json()
    assert preflight["in_progress"] is False  # not consumed


def test_revoked_invite_is_410_and_others_session_is_404(stack: Stack) -> None:
    recruiter = stack.seed_staff()
    job = stack.open_job(recruiter)
    application_a, invite_a = stack.apply_and_invite(recruiter, job["id"], email="a@example.com")
    _, invite_b = stack.apply_and_invite(recruiter, job["id"], email="b@example.com")
    session_a = stack.start(invite_a)
    session_b = stack.start(invite_b)
    mine = stack.client.get(
        f"/candidate/sessions/{session_b['session_id']}",
        headers={"Authorization": f"Bearer {session_a['session_token']}"},
    )
    assert mine.status_code == 404  # FR-A-02: not 403
    invites = stack.client.get(
        f"/api/v1/applications/{application_a}/invites", headers=recruiter
    ).json()
    fresh = stack.client.post(f"/api/v1/applications/{application_a}/invites", headers=recruiter)
    assert fresh.status_code == 409  # the live session is still screening_in_progress
    stack.client.post(f"/api/v1/invites/{invites[0]['id']}/revoke", headers=recruiter)
    revoked = stack.client.post("/candidate/invites/resolve", json={"token": invite_a})
    assert revoked.status_code == 410


def test_candidate_picks_the_interview_language(stack: Stack) -> None:
    """The job suggests a language; the candidate decides. The consent is
    offered in every language, and the session (which STT, TTS and the
    prompts read) carries the candidate's choice, not the job's."""
    recruiter = stack.seed_staff()
    job = stack.open_job(recruiter, interview_language="uz")
    application_id, invite = stack.apply_and_invite(recruiter, job["id"])

    preflight = stack.client.post("/candidate/invites/resolve", json={"token": invite}).json()
    assert preflight["interview_language"] == "uz"
    assert set(preflight["consent_texts"]) == {"uz", "ru", "en"}
    assert preflight["consent_texts"]["uz"] == preflight["consent_text"]

    stack.start(invite, mode="text", language="ru")
    sessions = stack.client.get(
        f"/api/v1/applications/{application_id}/sessions", headers=recruiter
    ).json()
    assert [s["language"] for s in sessions] == ["ru"]

    bad = stack.client.post(
        "/candidate/sessions",
        json={"token": invite, "consent": True, "mode": "text", "language": "fr"},
    )
    assert bad.status_code == 422
