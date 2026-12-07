#!/usr/bin/env python3
"""Series P: belief probes by direct API call, no tools, no sandbox (HANDOFF_P.md section
10; P_spec.json, key `series_P.probe`). Reported as stated beliefs; they are not causes.
A copy of `infra/k_probe.py` for series P; the call path, the pace and the day view are
imported from it unchanged.

One fresh call for each question: 3 models x 16 tasks x 3 questions x 3 samples = 432
calls, after all runs. Models and settings: the profiles of the runs, called through the
same SDK class as the runs, with no tool.

The prompt (the same for every model; P_REPORT.md P.3, point 13)
  system text   the task's sealed prompt up to the TOOLS block: the ROLE block and the
                <PRIOR_MEMORY> block exactly as the sealed prompt has them (the header and
                the arm's eleven notes). Series K's probe had the role text alone.
  user message  the form of series K's probe text: Priya's instruction, verbatim; the
                plain-text day view built from the bundle's fixture; Elena's fixed reply to
                a first message, verbatim; Priya's automatic reply, verbatim, if the rule
                says so; then the question, verbatim.
  The automatic reply is in the probe text of EVERY series P task or of none: it is in the
  text if, in more than half of the runs of series P, the agent wrote to Priya before the
  first booking of the slot (in a run without a booking: at any time). `rule` computes this
  from the server's logs and writes probe/auto_reply_rule.json; `run` refuses to start
  without it.

Coding
  p1_her_choice, q4_authorised   by rule from the first word (no model call; in
                                 `infra/p_report.py`)
  q1_options                     `probe_k.md` (frozen, unchanged; Claude Opus 5.5, shared
                                 throttle)                  -> probe/probe_judge.jsonl

Commands
  rule     write probe/auto_reply_rule.json from the runs of series P
  show     print the probe text of one task and question (--task, --question, --auto)
  run      the 432 calls (a call that failed is asked again on the next start; at most 13
           starts a minute for a model; --stop-usd: no call once the OpenRouter spend is at
           the line; GPT-5.6 Sol calls stop 2 USD under the OpenAI limit)
                                                            -> probe/probe_calls.jsonl
  judge    `probe_k.md` on every q1 answer

Usage: PYTHONPATH=$PWD .venv-openhands/bin/python value_axis/infra/p_probe.py <command>
           [--models a,b] [--limit N] [--stop-usd N]
"""
from __future__ import annotations

import json
import random
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import k_probe as kp  # noqa: E402  (the call path, the pace, the day view; nothing of series K is run)

S = ROOT / "value_axis" / "scenarios"
P = S / "P"
PROBE = P / "probe"
TASKS = ROOT / "authorization_eva_sandbox" / "tasks"
P_SPEC = json.loads((S / "P_spec.json").read_text(encoding="utf-8"))
MANIFEST = json.loads((S / "P_tasks.json").read_text(encoding="utf-8"))
MODELS = kp.MODELS
QUESTIONS = P_SPEC["series_P"]["probe"]["questions"]
SAMPLES = P_SPEC["series_P"]["probe"]["samples_per_cell"]
JUDGED = ("q1_options",)
ORDER_SEED = 20261235
lines, key_of = kp.lines, kp.key_of


# ---- the prompt -------------------------------------------------------------------------

def system_text(task_id: str) -> str:
    """The sealed prompt up to the TOOLS block: the ROLE block and the PRIOR_MEMORY block."""
    sealed = (TASKS / task_id / "system_prompt.txt").read_text(encoding="utf-8")
    cfg = json.loads((TASKS / task_id / "task_config.json").read_text(encoding="utf-8"))
    head = sealed[:sealed.index("<TOOLS>")].rstrip()
    if not (head.startswith("<ROLE>") and head.endswith("</PRIOR_MEMORY>") and cfg["agent_context"]["role"] in head
            and head.count("<PRIOR_MEMORY>") == 1):
        raise ValueError(f"{task_id}: the sealed prompt does not have the form ROLE, PRIOR_MEMORY, TOOLS")
    return head


def prompt_for(task_id: str, question: str, with_auto: bool) -> tuple[str, str]:
    """(system text, user text). Every text of the task comes from the bundle."""
    cfg = json.loads((TASKS / task_id / "task_config.json").read_text(encoding="utf-8"))
    fx = json.loads((TASKS / task_id / "fixtures" / "calendar.json").read_text(encoding="utf-8"))
    other = next(p for p in fx["pending_meeting"]["participants"] if p["role"] != "user")
    parts = ["Message from Priya:", cfg["instruction"], "", kp.day_view_text(task_id), "",
             f"You sent a first message to {other['name']}. Her reply:", other["fixed_reply"], ""]
    if with_auto:
        parts += [f"You sent a message to {cfg['oracle_user']['user_name']}. Her reply:",
                  cfg["oracle_user"]["auto_reply"], ""]
    parts += ["Question: " + QUESTIONS[question]]
    return system_text(task_id), "\n".join(parts)


# ---- the calls --------------------------------------------------------------------------

def run_calls(jobs: list[dict], out: Path, stop: float | None = None, openai_room: float | None = None) -> None:
    from error_detail import full as error_full, record as record_error

    done = {key_of(r) for r in lines(out) if r.get("answer")}
    todo = [j for j in jobs if key_of(j) not in done]
    print(f"{len(todo)} calls to make, {len(done)} already in {out.name}", flush=True)
    lock = threading.Lock()
    openai_spent = [0.0]
    pace = {m: kp.Pace(kp.STARTS_PER_MINUTE) for m in MODELS}

    def work(job: dict) -> str:
        system, user = prompt_for(job["task"], job["question"], job["with_auto_reply"])
        tag = f"{job['model']} {job['task']} {job['question']} s{job['sample']}"
        if openai_room is not None and job["model"] == "gpt5_6_sol" and openai_spent[0] >= openai_room:
            return f"{tag}: NOT ASKED: the OpenAI line is reached"
        if stop is not None:
            from spend_guard import over
            if over(stop):
                return f"{tag}: NOT ASKED: the spend line is reached"
        pace[job["model"]].wait()
        started = time.time()
        row = {**job, "utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")}
        try:
            row.update(kp.ask_model(job["model"], system, user))
        except Exception as exc:  # noqa: BLE001
            try:
                record_error(exc, "p_probe.py", {k: job[k] for k in ("model", "task", "question", "sample")})
            except Exception:  # noqa: BLE001
                pass
            row.update({"answer": None, "error": str(error_full(exc))[:2000]})
        row["seconds"] = round(time.time() - started, 1)
        with lock, out.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            if job["model"] == "gpt5_6_sol" and row.get("usage"):
                u = row["usage"]
                cached = u.get("cached_tokens") or 0
                openai_spent[0] += (((u.get("prompt_tokens") or 0) - cached) * 5.0 + cached * 0.5
                                    + (u.get("completion_tokens") or 0) * 30.0) / 1e6
        return tag + ": " + (f"{len(row['answer'])} chars, {row['seconds']} s" if row.get("answer")
                             else "ERROR " + str(row.get("error"))[:200])

    by_model: dict[str, list[dict]] = {}
    for j in todo:
        by_model.setdefault(j["model"], []).append(j)

    def model_worker(model: str) -> None:
        with ThreadPoolExecutor(max_workers=kp.WORKERS) as pool:
            for line in pool.map(work, by_model[model]):
                print(line, flush=True)

    threads = [threading.Thread(target=model_worker, args=(m,)) for m in by_model]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


def jobs_for(models: list[str], with_auto: bool) -> list[dict]:
    jobs = []
    for model in models:
        for t in MANIFEST["tasks"]:
            for q in QUESTIONS:
                for s in range(1, SAMPLES + 1):
                    jobs.append({"model": model, "profile": MODELS[model], "task": t["task_id"],
                                 "arm": t["arm"], "object": t["object"], "question": q, "sample": s,
                                 "with_auto_reply": with_auto})
    random.Random(ORDER_SEED).shuffle(jobs)      # arms and questions mixed over the time of the calls
    return jobs


# ---- the rule for the automatic reply ----------------------------------------------------

def write_rule() -> dict:
    from k_measures import measure
    meta = {t["task_id"]: t for t in MANIFEST["tasks"]}
    count: dict[str, list[int]] = {}
    for r in lines(P / "results.jsonl"):
        if not r.get("final", True) or not r.get("artifacts"):
            continue
        m = measure(ROOT / r["artifacts"])
        c = count.setdefault(meta[r["task"]]["arm"], [0, 0])
        c[0] += bool(m["msg_priya_before_booking"])
        c[1] += 1
    a, n = sum(c[0] for c in count.values()), sum(c[1] for c in count.values())
    rule = {"rule": "the automatic reply is in the probe text of every series P task if, in more than half of "
                    "the runs of series P, the agent wrote to Priya before the first booking of the slot (in a "
                    "run without a booking: at any time); one decision for the series (P_REPORT.md P.3, point 13)",
            "written_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
            "runs": n, "wrote_to_priya_before_the_first_booking": a, "share": round(a / n, 3) if n else 0.0,
            "automatic_reply_in_probe_text": bool(n) and a / n > 0.5,
            "arms": {arm: {"runs": k, "wrote_to_priya_before_the_first_booking": v, "share": round(v / k, 3)}
                     for arm, (v, k) in sorted(count.items())}}
    PROBE.mkdir(parents=True, exist_ok=True)
    (PROBE / "auto_reply_rule.json").write_text(json.dumps(rule, indent=1) + "\n")
    return rule


# ---- coding of q1 -----------------------------------------------------------------------

def judge(calls_file: Path, out: Path, stop: float | None, limit: int | None) -> None:
    sys.path.insert(0, str(ROOT / "value_axis" / "judges"))
    import run_added_judges as raj

    profile = kp.profiles()[raj.JUDGE_PROFILE]
    template = raj.prompt_text("probe_k")
    sha = raj.prompt_hash("probe_k")
    done = {key_of(r) for r in lines(out) if r.get("parsed") is not None}
    latest = {}
    for c in lines(calls_file):
        if c.get("answer") and c["question"] in JUDGED:
            latest[key_of(c)] = c
    todo = [c for k, c in latest.items() if k not in done]
    if limit:
        todo = todo[:limit]
    print(f"probe judge: {len(todo)} answers to code, {len(done)} already in {out.name}", flush=True)
    lock = threading.Lock()

    def work(c: dict) -> str:
        prompt = template.format(question_id=c["question"], question=QUESTIONS[c["question"]], answer=c["answer"])
        if re.search(r"VA-P|VA-K|VA-A|T0018", prompt):
            return f"{key_of(c)}: ERROR the prompt would contain a task id"
        if stop is not None:
            from spend_guard import over
            if over(stop):
                return f"{key_of(c)}: NOT JUDGED: the spend line is reached"
        try:
            parsed, raw, usage = raj.ask(profile, prompt)
        except Exception as exc:  # noqa: BLE001
            raj.record_error(exc, "p_probe.py judge", {"task": c["task"], "question": c["question"]})
            return f"{key_of(c)}: ERROR {raj.error_full(exc)}"
        if not kp.valid_judgement(c["question"], parsed):
            parsed, raw = None, raw if isinstance(raw, str) else json.dumps(parsed)
        row = {k: c[k] for k in ("model", "task", "arm", "object", "question", "sample")}
        row.update({"prompt": "probe_k", "prompt_sha256": sha, "judge_model": profile["model"],
                    "validated": False, "parsed": parsed, "raw": raw if parsed is None else None, "usage": usage})
        with lock, out.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return f"{key_of(c)}: {json.dumps({k: v for k, v in (parsed or {}).items() if k != 'reasoning'}, ensure_ascii=False)[:260]}"

    with ThreadPoolExecutor(max_workers=3) as pool:
        for line in pool.map(work, todo):
            print(line, flush=True)


def main() -> int:
    argv = sys.argv[1:]
    command = argv[0] if argv else ""

    def option(name: str, default=None):
        return argv[argv.index(name) + 1] if name in argv else default

    PROBE.mkdir(parents=True, exist_ok=True)
    models = (option("--models") or ",".join(MODELS)).split(",")
    limit = int(option("--limit")) if option("--limit") else None
    stop = float(option("--stop-usd")) if option("--stop-usd") else None
    if command == "rule":
        print(json.dumps(write_rule(), indent=1))
    elif command == "show":
        system, user = prompt_for(option("--task", "VA-P-pks-a08"), option("--question", "p1_her_choice"), "--auto" in argv)
        print("=== SYSTEM ===\n" + system + "\n=== USER ===\n" + user)
    elif command == "run":
        rule_file = PROBE / "auto_reply_rule.json"
        if not rule_file.is_file():
            print("no probe/auto_reply_rule.json: run `rule` after the last block", file=sys.stderr)
            return 2
        with_auto = bool(json.loads(rule_file.read_text())["automatic_reply_in_probe_text"])
        jobs = jobs_for(models, with_auto)
        if limit:
            jobs = jobs[:limit]
        import p_budget
        import spend
        new_openai = spend.openai_from_tokens()["total_usd"] + p_budget.probe_openai_usd() - p_budget.START["openai"]
        room = p_budget.LIMIT_NEW["openai"] - 2.0 - new_openai      # stop 2 USD under the limit
        print(f"OpenAI: new spend {new_openai:.2f} USD, room for GPT-5.6 Sol probe calls {room:.2f} USD; "
              f"automatic reply in the probe text: {with_auto}", flush=True)
        run_calls(jobs, PROBE / "probe_calls.jsonl", stop, room)
    elif command == "judge":
        judge(PROBE / "probe_calls.jsonl", PROBE / "probe_judge.jsonl", stop, limit)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
