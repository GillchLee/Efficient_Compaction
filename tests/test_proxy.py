"""Proxy tests against a fake upstream that speaks all three dialects (streaming and not)."""
import json

import httpx
import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

from optlimit.controller import ControllerConfig
from optlimit.proxy import ProxyConfig, create_app

pytestmark = pytest.mark.asyncio


def _count(body: dict) -> int:
    """Fake tokenizer: 1 token per 4 chars of the whole message array."""
    key = "input" if "input" in body else "messages"
    return len(json.dumps(body.get(key, ""))) // 4 + 100


async def anthropic(request: Request):
    body = await request.json()
    p = _count(body)
    if body.get("stream"):
        async def gen():
            yield f'event: message_start\ndata: {json.dumps({"type": "message_start", "message": {"usage": {"input_tokens": 10, "cache_creation_input_tokens": 20, "cache_read_input_tokens": p - 30, "output_tokens": 1}}})}\n\n'.encode()
            yield b'event: content_block_delta\ndata: {"type":"content_block_delta","delta":{"type":"text_delta","text":"hi"}}\n\n'
            yield b'event: message_delta\ndata: {"type":"message_delta","usage":{"output_tokens":7}}\n\n'
            yield b'event: message_stop\ndata: {"type":"message_stop"}\n\n'
        return StreamingResponse(gen(), media_type="text/event-stream")
    return JSONResponse({"type": "message", "content": [{"type": "text", "text": "hi"}],
                         "usage": {"input_tokens": 10, "cache_creation_input_tokens": 20,
                                   "cache_read_input_tokens": p - 30, "output_tokens": 7}})


async def chat(request: Request):
    body = await request.json()
    p = _count(body)
    assert not body.get("stream") or body["stream_options"]["include_usage"]
    if body.get("stream"):
        async def gen():
            yield b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
            yield ('data: ' + json.dumps({"choices": [], "usage": {"prompt_tokens": p, "completion_tokens": 7,
                                                                    "total_tokens": p + 7,
                                                                    "prompt_tokens_details": {"cached_tokens": p - 50}}}) + '\n\n').encode()
            yield b'data: [DONE]\n\n'
        return StreamingResponse(gen(), media_type="text/event-stream")
    return JSONResponse({"choices": [{"message": {"role": "assistant", "content": "hi"}}],
                         "usage": {"prompt_tokens": p, "completion_tokens": 7, "total_tokens": p + 7,
                                   "prompt_tokens_details": {"cached_tokens": p - 50}}})


async def responses(request: Request):
    body = await request.json()
    p = _count(body)

    async def gen():
        yield b'event: response.created\ndata: {"type":"response.created"}\n\n'
        yield ('event: response.completed\ndata: ' + json.dumps({"type": "response.completed", "response": {
            "usage": {"input_tokens": p, "output_tokens": 7, "total_tokens": p + 7,
                      "input_tokens_details": {"cached_tokens": p - 50}}}}) + '\n\n').encode()
    return StreamingResponse(gen(), media_type="text/event-stream")


upstream = Starlette(routes=[Route("/v1/messages", anthropic, methods=["POST"]),
                             Route("/v1/chat/completions", chat, methods=["POST"]),
                             Route("/v1/responses", responses, methods=["POST"])])


def make(tmp_path, trigger, **ctl):
    cfg = ProxyConfig(anthropic_upstream="http://up", openai_upstream="http://up", trigger=trigger,
                      log_path=str(tmp_path / "log.jsonl"), signal_high=900_000, signal_low_cap=50_000,
                      controller=ControllerConfig(reread_cost=False, **ctl), transport=httpx.ASGITransport(app=upstream))
    return create_app(cfg), cfg


def grow(messages, n):
    messages = list(messages)
    messages.append({"role": "assistant", "content": "x" * 400})
    messages.append({"role": "user", "content": "y" * 400 * n})
    return messages


async def test_anthropic_usage_rewrite_until_compaction(tmp_path):
    app, cfg = make(tmp_path, "usage", mode="fixed", fixed_limit=3000, g_prior=200, Lp=500, min_window_turns=1)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://p") as c:
        msgs = [{"role": "user", "content": "task " * 50}]
        fired_at = None
        for t in range(40):
            body = {"model": "m", "messages": msgs, "stream": t % 2 == 0,
                    "metadata": {"user_id": json.dumps({"session_id": "S1"})}}
            r = await c.post("/v1/messages", json=body)
            assert r.status_code == 200
            text = r.text
            if "message_start" in text:
                ev = [json.loads(l[6:]) for l in text.splitlines() if l.startswith("data: ")]
                usage = ev[0]["message"]["usage"]
            else:
                usage = r.json()["usage"]
            if usage["input_tokens"] >= 900_000:
                fired_at = t
                break
            assert usage["input_tokens"] <= 50_000
            msgs = grow(msgs, 3)
        assert fired_at is not None
    recs = [json.loads(l) for l in open(cfg.log_path)]
    true = [r["prompt"] for r in recs]
    assert true[-1] + 200 >= 3000
    assert all(r["session"] == "cc:S1" for r in recs)
    assert recs[-1]["decision"]["compact_now"] and recs[-1]["reported_prompt"] == 900_000


async def test_openai_chat_error_trigger_then_window_restart(tmp_path):
    app, cfg = make(tmp_path, "error", mode="fixed", fixed_limit=2500, g_prior=100, Lp=300, min_window_turns=1)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://p") as c:
        msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "task " * 50}]
        got_error = False
        for t in range(40):
            r = await c.post("/v1/chat/completions", json={"model": "m", "messages": msgs, "stream": True})
            if r.status_code == 400:
                assert "context_length_exceeded" in r.text
                got_error = True
                break
            msgs = grow(msgs, 2)
        assert got_error
        # harness summarises (summary call passes through) and restarts with a short history
        r = await c.post("/v1/chat/completions", json={"model": "m", "messages": msgs + [
            {"role": "user", "content": "You are about to hand off your work to another AI agent. Summarise."}]})
        assert r.status_code == 200
        r = await c.post("/v1/chat/completions", json={"model": "m", "messages": msgs[:2] + [
            {"role": "user", "content": "Here are the answers the other agent provided.\n\nContinue."}]})
        assert r.status_code == 200 and r.json()["usage"]["prompt_tokens"] < 2500  # error mode never rewrites
    recs = [json.loads(l) for l in open(cfg.log_path)]
    kinds = [(r["kind"], r["action"]) for r in recs]
    assert ("main", "rejected") in kinds
    assert ("summary", "forwarded") in kinds
    assert recs[-1]["decision"]["window_start"] and recs[-1]["decision"]["window_idx"] == 1
    ctl = app.state.controller
    s = next(iter(ctl.sessions.values()))
    assert s.n_compactions == 1 and not s.pending_compact


async def test_responses_stream_usage_rewrite_and_shadow(tmp_path):
    app, cfg = make(tmp_path, "off", mode="formula", Lp=300, alpha=10, g_prior=100)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://p") as c:
        items = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "task " * 50}]}]
        for _ in range(3):
            r = await c.post("/v1/responses", json={"model": "m", "instructions": "be good", "input": items, "stream": True})
            assert r.status_code == 200
            done = [json.loads(l[6:]) for l in r.text.splitlines() if l.startswith("data: ")][-1]
            assert done["response"]["usage"]["input_tokens"] < 50_000  # untouched in shadow
            items = items + [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "x" * 400}]},
                             {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "y" * 800}]}]
    recs = [json.loads(l) for l in open(cfg.log_path)]
    assert [r["decision"]["turn_idx"] for r in recs] == [1, 2, 3]
    assert recs[-1]["decision"]["limit"] is not None and recs[-1]["reported_prompt"] is None
    assert recs[1]["decision"]["g_hat"] > 100  # grew after observing a delta


async def test_usage_mode_rewrites_responses_dialect(tmp_path):
    app, cfg = make(tmp_path, "usage", mode="fixed", fixed_limit=100, Lp=10, g_prior=10, min_window_turns=1,
                    L0_mode="fixed", L0_fixed=0)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://p") as c:
        items = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "task " * 200}]}]
        r = await c.post("/v1/responses", json={"model": "m", "input": items, "stream": True})
        done = [json.loads(l[6:]) for l in r.text.splitlines() if l.startswith("data: ")][-1]
        assert done["response"]["usage"]["input_tokens"] == 900_000
        assert done["response"]["usage"]["total_tokens"] == 900_007


async def test_summary_call_usage_feeds_balance_cost(tmp_path):
    """A harness compaction call seen by the proxy updates the learned terms of C (balance mode)."""
    app, cfg = make(tmp_path, "usage", mode="balance", g_prior=200, Lp=500, m=1.0, gamma=1.0,
                    summary_out=100.0, beta=50.0, alpha=10.0, min_window_turns=1,
                    learn_lp=True, learn_summary_out=True, learn_weight=1.0, learn_recent=0)
    ctl = app.state.controller
    meta = {"metadata": {"user_id": json.dumps({"session_id": "S2"})}}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://p") as c:
        msgs = [{"role": "user", "content": "task " * 50}]
        for _ in range(3):
            r = await c.post("/v1/messages", json={"model": "m", "messages": msgs, **meta})
            assert r.status_code == 200
            msgs = grow(msgs, 3)
        key = next(iter(ctl.sessions))
        C_before = ctl.compaction_cost(ctl.session(key))
        # Claude Code's compaction request: same session, summary prompt as the last user message
        summ = msgs + [{"role": "user", "content": "Your task is to create a detailed summary of the conversation so far"}]
        r = await c.post("/v1/messages", json={"model": "m", "messages": summ, **meta})
        assert r.status_code == 200
        # first request of the new window: [summary, continue]
        r = await c.post("/v1/messages", json={"model": "m", "messages": [{"role": "user", "content": "s " * 200}], **meta})
        assert r.status_code == 200
    s = ctl.session(key)
    assert s.n_compactions == 1
    assert s.so_obs == [7.0]              # completion tokens of the summary call
    assert len(s.lp_obs) == 1             # post-compaction prefill observed
    assert ctl.compaction_cost(s) != C_before
    recs = [json.loads(l) for l in open(cfg.log_path)]
    assert [r["kind"] for r in recs].count("summary") == 1



async def test_proxy_sets_api_trigger_to_limit(tmp_path):
    app, cfg = make(tmp_path, "off", mode="fixed", fixed_limit=87000)
    seen = {}

    async def capture(request: Request):
        seen["body"] = await request.json()
        return JSONResponse({"type": "message", "content": [], "usage": {"input_tokens": 100, "output_tokens": 1}})
    cfg.transport = httpx.ASGITransport(app=Starlette(routes=[Route("/v1/messages", capture, methods=["POST"])]))
    app = create_app(cfg)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://p") as c:
        body = {"model": "m", "messages": [{"role": "user", "content": "hi"}],
                "context_management": {"edits": [{"type": "compact_20260112", "trigger": {"type": "input_tokens", "value": 150000}}]}}
        assert (await c.post("/v1/messages", json=body)).status_code == 200
    assert seen["body"]["context_management"]["edits"][0]["trigger"]["value"] == 87000


async def test_error_trigger_waits_for_min_window_turns(tmp_path):
    """A decided compaction is held until the window has min_window_turns main turns."""
    app, cfg = make(tmp_path, "error", mode="fixed", fixed_limit=100, lookahead=0, Lp=0, L0_mode="fixed", L0_fixed=0)
    cfg.min_window_turns = 3
    app = create_app(cfg)
    statuses = []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://p") as c:
        msgs = [{"role": "user", "content": "task " * 50}]
        for _ in range(4):
            r = await c.post("/v1/chat/completions", json={"model": "m", "messages": msgs})
            statuses.append(r.status_code)
            msgs = grow(msgs, 1)
    # turn 1 decides (prompt >= 100); turns 2 and 3 are still let through; the 4th request
    # (window now 3 turns long) gets the context-length error
    assert statuses == [200, 200, 200, 400]


async def test_stream_reaches_client_uncompressed(tmp_path):
    """The upstream may gzip the SSE body; the relayed stream must be plain text and still parsed."""
    import gzip
    seen = {}

    async def gz(request: Request):
        seen["accept_encoding"] = request.headers.get("accept-encoding")
        ev = ('event: message_start\ndata: ' + json.dumps({"type": "message_start", "message": {"usage": {
            "input_tokens": 5, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 995, "output_tokens": 1}}})
              + '\n\nevent: message_stop\ndata: {"type":"message_stop"}\n\n').encode()
        body = gzip.compress(ev)

        async def gen():
            yield body
        return StreamingResponse(gen(), media_type="text/event-stream", headers={"content-encoding": "gzip"})
    app, cfg = make(tmp_path, "off", mode="off")
    cfg.transport = httpx.ASGITransport(app=Starlette(routes=[Route("/v1/messages", gz, methods=["POST"])]))
    app = create_app(cfg)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://p") as c:
        r = await c.post("/v1/messages", json={"model": "m", "stream": True, "messages": [{"role": "user", "content": "hi"}]},
                         headers={"accept-encoding": "gzip"})
    assert seen["accept_encoding"] == "identity"
    assert "message_start" in r.text and "content-encoding" not in r.headers
    rec = [json.loads(l) for l in open(cfg.log_path)][-1]
    assert rec["prompt"] == 1000 and rec["cached"] == 995


async def test_orphan_summary_call_is_charged_to_the_compacting_session(tmp_path):
    """terminus-2's questions subagent starts a fresh chat: with attach_orphan_summaries its
    usage joins the trial's session instead of opening a new one."""
    cfg = ProxyConfig(anthropic_upstream="http://up", openai_upstream="http://up", trigger="error",
                      log_path=str(tmp_path / "log.jsonl"), signal_high=900_000, signal_low_cap=50_000,
                      attach_orphan_summaries=True,
                      controller=ControllerConfig(reread_cost=False, mode="fixed", fixed_limit=2500, g_prior=100, Lp=300,
                                                  min_window_turns=1, learn_summary_out=True, learn_weight=1.0, learn_recent=0),
                      transport=httpx.ASGITransport(app=upstream))
    app = create_app(cfg)
    ctl = app.state.controller
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://p") as c:
        msgs = [{"role": "user", "content": "task " * 50}]
        for t in range(40):
            r = await c.post("/v1/messages", json={"model": "m", "messages": msgs})
            if r.status_code == 400:
                break
            msgs = grow(msgs, 2)
        assert r.status_code == 400
        main_key = next(iter(ctl.sessions))
        # summary call on the same root, then the questions subagent with a new root
        r = await c.post("/v1/messages", json={"model": "m", "messages": msgs + [
            {"role": "user", "content": "You are about to hand off your work to another AI agent. Summarise."}]})
        assert r.status_code == 200
        r = await c.post("/v1/messages", json={"model": "m", "messages": [
            {"role": "user", "content": "You are picking up work from a previous AI agent on this task: ..."}]})
        assert r.status_code == 200
        # new window of the main loop
        r = await c.post("/v1/messages", json={"model": "m", "messages": msgs[:1] + [
            {"role": "user", "content": "Here are the answers the other agent provided.\n\nContinue."}]})
        assert r.status_code == 200
    assert list(ctl.sessions) == [main_key]            # no orphan session was created
    s = ctl.sessions[main_key]
    assert s.so_obs == [14.0]                            # both compaction calls' completion tokens (7 + 7)
    recs = [json.loads(l) for l in open(cfg.log_path)]
    orphan = [r for r in recs if r.get("orphan_session")]
    assert len(orphan) == 1 and orphan[0]["session"] == main_key and orphan[0]["kind"] == "summary"


def test_cost_budget_stops_session(monkeypatch, tmp_path):
    """OPTLIMIT_COST_BUDGET_USD: after the budget is spent, the next main request gets a tool-less final answer."""
    monkeypatch.setenv("OPTLIMIT_COST_BUDGET_USD", "0.002")
    monkeypatch.setenv("OPTLIMIT_BUDGET_PRICES", "0.015,0.075,0.30")
    seen = []

    def upstream(request: httpx.Request):
        body = json.loads(request.content)
        seen.append(body)
        stop = "exhausted" in json.dumps(body.get("input"))
        usage = {"input_tokens": 30 if stop else 40000,
                 "input_tokens_details": {"cached_tokens": 0 if stop else 30000},
                 "output_tokens": 20 if stop else 500, "total_tokens": 0}
        events = [{"type": "response.output_item.done",
                   "item": {"type": "message", "role": "assistant",
                            "content": [{"type": "output_text", "text": "stopmsg" if stop else "ok"}]}},
                  {"type": "response.completed", "response": {"id": "r1", "usage": usage}}]
        data = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=data)

    log = tmp_path / "proxy.jsonl"
    app = create_app(ProxyConfig(openai_upstream="http://up", trigger="off", log_path=str(log),
                                 transport=httpx.MockTransport(upstream)))

    def req():
        return {"model": "m", "instructions": "sys", "stream": True, "tools": [{"type": "function", "name": "shell"}],
                "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Do the task."}]}]}

    from starlette.testclient import TestClient
    with TestClient(app) as c:
        texts = [c.post("/v1/responses", json=req(), headers={"x-codex-thread-id": "T1"}).text for _ in range(3)]
        other = c.post("/v1/responses", json=req(), headers={"x-codex-thread-id": "T2"}).text
    # each call costs (30000*0.015 + 10000*0.075 + 500*0.30) / 1e6 = $0.00135: two calls pass, the third is stopped
    assert ["stopmsg" in t for t in texts] == [False, False, True]
    assert "stopmsg" not in other                      # the budget is per session
    assert "tools" not in seen[2] and seen[2]["max_output_tokens"] == 2000
    recs = [json.loads(line) for line in log.read_text().splitlines()]
    assert [r["action"] for r in recs if r["session"] == "cx:T1"] == ["forwarded", "forwarded", "budget_stop"]
    assert recs[1]["spent_usd"] == pytest.approx(0.0027)
