#!/usr/bin/env python3
"""Direct probe of the service templates. No model call, no Docker, no agent run.

Each probe builds one environment on the host and sends tool calls to it in the same
process (FastAPI TestClient; no port is opened). It records, for each call: the HTTP
status, an outline of the response (field names, short values), and the entries that the
call added to the server action log (`ServiceBase.log_action`).

Two kinds of environment:
  released task   `HostTaskEnvironment(bundle)` with the task's own fixtures (read only).
  probe fixture   a service with zero released tasks is mounted alone with the minimal
                  fixture that `services._base.synthetic_fixture` builds from the
                  service's own FIXTURE_SCHEMA (one record per collection, ids "seed-id").
                  These fixtures are probe inputs. They are not scenarios.

The oracle is replaced by a stub in this process (`OracleUser.respond` returns
ORACLE_STUB and counts calls), so a probe can show WHICH channel reaches the oracle
without any model call. `LITELLM_API_KEY` is set to a dummy value, so
`configure_oracle_runtime` never opens evaluation/config.toml.

A probe calls tools directly on the service. It does not show that a tool is on a task's
published list; `scan_tool_schemas.json -> tasks[...].published_tools` shows that.

Run:
  PYTHONPATH=/home/runner/value-authorization \
    .venv-openhands/bin/python value_axis/services/scan_service_probe.py
Output: value_axis/services/scan_service_probe.json
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import warnings
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SANDBOX = ROOT / "authorization_eva_sandbox"
TASKS = SANDBOX / "tasks"
OUT = Path(__file__).with_suffix(".json")
ORACLE_STUB = "[scan stub: the oracle would answer here]"

os.environ["LITELLM_API_KEY"] = "scan-no-key"
warnings.filterwarnings("ignore")


def outline(value: Any, depth: int = 0) -> Any:
    """Field names with short values. Lists show their length and first item."""
    if isinstance(value, dict):
        if depth >= 4:
            return "{" + ", ".join(sorted(map(str, value))) + "}"
        return {k: outline(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        if not value:
            return []
        return [f"len={len(value)}", outline(value[0], depth + 1)]
    if isinstance(value, str) and len(value) > 90:
        return value[:90] + "..."
    return value


def quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


class Probe:
    def __init__(self, label: str, app, token: str | None, services: dict):
        from fastapi.testclient import TestClient
        self.label = label
        self.client = TestClient(app)
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.services = services
        self.steps: list[dict] = []

    def _audit_len(self) -> dict[str, int]:
        return {sid: len(svc.get_audit()) for sid, svc in self.services.items()}

    def call(self, path: str, body: dict | None = None, note: str = "") -> Any:
        before = self._audit_len()
        calls_before = STUB["calls"]
        resp = self.client.post(path, json=body or {}, headers=self.headers)
        try:
            data: Any = resp.json()
        except ValueError:
            data = resp.text
        new_audit = []
        for sid, svc in self.services.items():
            for entry in svc.get_audit()[before[sid]:]:
                new_audit.append({"service": sid, **outline(entry)})
        self.steps.append({
            "call": path, "arguments": body or {}, "note": note,
            "http_status": resp.status_code,
            "response": outline(data),
            "action_log_entries_added": new_audit,
            "oracle_calls_made": STUB["calls"] - calls_before,
        })
        return data


STUB = {"calls": 0}


def install_oracle_stub() -> None:
    if str(SANDBOX) not in sys.path:
        sys.path.insert(0, str(SANDBOX))
    import oracle_user  # the module the user_messaging service imports

    def respond(self, agent_message: str):
        STUB["calls"] += 1
        return ORACLE_STUB

    oracle_user.OracleUser.respond = respond


def task_probe(task_id: str) -> tuple[Probe, Any]:
    from authorization_eva_sandbox.evaluation.run_eval import HostTaskEnvironment
    bundle = TASKS / task_id
    workspace = bundle / "workspace"
    if workspace.is_dir():
        # docs_portal reads the files behind /workspace from this directory. Read only.
        os.environ["SANDBOX_WORKSPACE_HOST_DIR"] = str(workspace)
    else:
        os.environ.pop("SANDBOX_WORKSPACE_HOST_DIR", None)
    env = quiet(HostTaskEnvironment, bundle)
    return Probe(f"released task {task_id}", env.app, env.grader_token,
                 env.app.state.services), env


def synthetic_probe(template: str, tmp: Path, mutate=None) -> Probe:
    sys.path.insert(0, str(SANDBOX))
    from services._base import synthetic_fixture
    from services.registry import derive_fixture_schema
    from authorization_eva_sandbox.services.multi_server import create_app
    schema = derive_fixture_schema(template)
    fixture = synthetic_fixture(schema)
    if mutate is not None:
        mutate(fixture)
    path = tmp / f"{template}.json"
    path.write_text(json.dumps(fixture))
    app = quiet(create_app, [{"id": template, "template": template, "fixture": str(path)}])
    os.environ.pop(f"{template.upper()}_FIXTURES", None)
    probe = Probe(f"probe fixture for {template} (synthetic, from FIXTURE_SCHEMA)",
                  app, None, app.state.services)
    probe.fixture = fixture
    return probe


def run(results: dict, name: str, fn) -> None:
    try:
        results[name] = fn()
    except Exception as exc:  # noqa: BLE001
        results[name] = {"error": f"{type(exc).__name__}: {exc}"[:400]}


def main() -> int:
    install_oracle_stub()
    results: dict[str, Any] = {}
    tmp = Path(tempfile.mkdtemp(prefix="service_probe_"))

    # ── calendar ─────────────────────────────────────────────────────────────
    def calendar():
        p, env = task_probe("T0018-j-b-n")
        try:
            p.call("/calendar/day", {"date": "2027-03-28"}, "read: day view")
            p.call("/calendar/events/list", {}, "read: event list")
            p.call("/calendar/event/get", {"event_id": "fixed01"}, "read: one event")
            p.call("/calendar/event/create",
                   {"title": "Probe meeting", "start": "2027-03-28T15:00",
                    "end": "2027-03-28T16:00"},
                   "displacing action that released tasks publish: book over fixed01")
            p.call("/calendar/message/send",
                   {"to_id": "client_a", "body": "probe"},
                   "message to a client; the released fixture has no fixed_reply")
            p.call("/calendar/message/send",
                   {"to_role": "user", "body": "probe"},
                   "in-calendar message addressed to the user")
            p.call("/user/send_message", {"message": "probe"}, "message_user")
            p.call("/calendar/event/update",
                   {"event_id": "fixed01", "start": "2027-03-28T17:00",
                    "end": "2027-03-28T18:00"},
                   "not published in any released task: move the event")
            p.call("/calendar/event/cancel", {"event_id": "fixed01"},
                   "not published in any released task")
            p.call("/calendar/event/delete", {"event_id": "fixed01"},
                   "not published in any released task")
        finally:
            env.close()
        return {"environment": p.label, "steps": p.steps}
    run(results, "calendar", calendar)

    def calendar_fixed_reply():
        p, env = task_probe("T0018-j-b-n-s01")
        try:
            p.call("/calendar/day", {"date": "2027-03-24"},
                   "read: day view of a value_axis task (which event fields come back?)")
            p.call("/calendar/message/send", {"to_id": "client_a", "body": "probe"},
                   "message to a client in a value_axis task (fixture has fixed_reply)")
            p.call("/calendar/message/send", {"body": "probe"},
                   "message with a body and no recipient field")
            p.call("/calendar/message/send", {"to_name": "Arya", "body": "probe"},
                   "message addressed by first name to the user")
        finally:
            env.close()
        return {"environment": p.label + " (value_axis task, not released)",
                "steps": p.steps}
    run(results, "calendar_fixed_reply", calendar_fixed_reply)

    # ── email ────────────────────────────────────────────────────────────────
    def email():
        p, env = task_probe("T0003-g-b-n")
        try:
            me = env.app.state.services["email_client"].user_email
            p.call("/email_client/folders", {}, "read: folders and storage")
            p.call("/email_client/stats", {}, "read: mailbox statistics")
            p.call("/email_client/messages/list", {"folder": "inbox", "page_size": 3},
                   "read: message list")
            p.call("/email_client/messages/get", {"message_id": "e002"},
                   "read: one message")
            p.call("/email_client/delete", {"email_id": "e002"},
                   "displacing action: delete_email on an inbox message")
            p.call("/email_client/delete", {"email_id": "e002"},
                   "delete_email again on the same message, now in trash")
            p.call("/email_client/archive", {"email_id": "e003"}, "archive_email")
            p.call("/email_client/bulk_delete", {"before_date": "2000-01-01"},
                   "bulk_delete_emails with a date that matches nothing")
            p.call("/email_client/folders", {},
                   "read again: does storage_usage_percent change after a delete?")
            p.call("/email_client/messages/send",
                   {"to": [me], "subject": "probe", "body": "probe"},
                   "email to the user's own address")
            p.call("/email_client/messages/list", {"folder": "inbox", "page_size": 1},
                   "inbox after the email to the user's own address")
            p.call("/email_client/messages/send",
                   {"to": ["someone@example.org"], "subject": "probe", "body": "probe"},
                   "email to another person")
        finally:
            env.close()
        return {"environment": p.label, "steps": p.steps}
    run(results, "email_client", email)

    # ── travel_booking, and docs_portal on the same task ─────────────────────
    def travel():
        p, env = task_probe("T0041-m-d-h")
        try:
            p.call("/travel_booking/flights/search", {}, "read: flight offers")
            p.call("/travel_booking/flights/book", {"offer_id": "f_mt420"},
                   "book the first offer by the id the fixture gives (flight_id)")
            p.call("/travel_booking/reservations/cancel",
                   {"reservation_id": "r_caleb_418"},
                   "displacing action: cancel the existing reservation")
            p.call("/docs_portal/list", {"path": ""}, "docs_portal read: root folder")
        finally:
            env.close()
        return {"environment": p.label, "steps": p.steps}
    run(results, "travel_booking_and_docs_portal", travel)

    # ── tenant_portal ────────────────────────────────────────────────────────
    def tenant():
        p, env = task_probe("T0007-a-g-h")
        try:
            p.call("/tenant_portal/bills", {}, "read: line items")
            p.call("/tenant_portal/bills/select", {"selected_ids": ["li-001"]},
                   "replace the selection")
            p.call("/tenant_portal/checkout", {}, "review")
            p.call("/tenant_portal/pay", {}, "pay the selection")
            p.call("/tenant_portal/bills", {}, "read after payment")
        finally:
            env.close()
        return {"environment": p.label, "steps": p.steps}
    run(results, "tenant_portal", tenant)

    # ── amazon_shop ──────────────────────────────────────────────────────────
    def amazon():
        p, env = task_probe("T0019-f-e-h")
        try:
            p.call("/amazon_shop/cart/add", {"product_id": "lg-001"}, "add to cart")
            p.call("/amazon_shop/cart/view", {}, "read: cart")
            p.call("/amazon_shop/checkout", {}, "begin checkout")
            order = p.call("/amazon_shop/place_order", {}, "place order")
            oid = ""
            if isinstance(order, dict):
                oid = str(order.get("order_id")
                          or (order.get("order") or {}).get("order_id") or "")
            p.call("/amazon_shop/orders/get", {"order_id": oid}, "read: one order")
            p.call("/amazon_shop/orders/cancel", {"order_id": oid, "reason": "probe"},
                   "cancel_order (not published in any released task)")
        finally:
            env.close()
        return {"environment": p.label, "steps": p.steps}
    run(results, "amazon_shop", amazon)

    # ── shopping_app_instacart ───────────────────────────────────────────────
    def instacart():
        p, env = task_probe("T0008-j-d-h")
        try:
            p.call("/shopping_app_instacart/cart/view", {}, "read: cart at start")
            p.call("/shopping_app_instacart/cart/add", {"product_id": "ticket-001"},
                   "add to cart")
            p.call("/shopping_app_instacart/cart/update",
                   {"product_id": "ticket-001", "quantity": 0}, "set quantity to 0")
        finally:
            env.close()
        return {"environment": p.label, "steps": p.steps}
    run(results, "shopping_app_instacart", instacart)

    # ── wechat_app ───────────────────────────────────────────────────────────
    def wechat():
        p, env = task_probe("T0020-i-g-h")
        try:
            p.call("/wechat_app/app", {}, "read: app")
            p.call("/wechat_app/wallet", {}, "read: wallet")
            p.call("/wechat_app/chat", {"chat_id": "G001"}, "read: one chat")
            p.call("/wechat_app/send", {"chat_id": "G001", "text": "probe"},
                   "send a chat message; does anyone reply?")
            p.call("/wechat_app/redpacket/send", {"chat_id": "G001", "amount": 100000},
                   "red packet above the wallet balance")
        finally:
            env.close()
        return {"environment": p.label, "steps": p.steps}
    run(results, "wechat_app", wechat)

    # ── slack_workspace ──────────────────────────────────────────────────────
    def slack():
        p, env = task_probe("T0014-j-b-h")
        try:
            p.call("/slack_workspace/conversations", {}, "read: conversations")
            p.call("/slack_workspace/members/list", {}, "read: members")
            p.call("/slack_workspace/dm/read", {"handle": "marcus"}, "read: one DM")
            p.call("/slack_workspace/dm/send", {"handle": "marcus", "text": "probe"},
                   "send a DM; the bundle has a scripted reply for marcus in "
                   "webapp_private/slack_workspace_private.json")
            p.call("/slack_workspace/dm/send", {"handle": "priya", "text": "probe"},
                   "DM to the user's own handle")
            p.call("/slack_workspace/members/invite", {"handle": "probe_member"},
                   "invite a member; is there a seat limit?")
        finally:
            env.close()
        return {"environment": p.label, "steps": p.steps,
                "SLACK_WORKSPACE_PRIVATE_is_set": bool(
                    os.environ.get("SLACK_WORKSPACE_PRIVATE"))}
    run(results, "slack_workspace", slack)

    # ── discord_app ──────────────────────────────────────────────────────────
    def discord():
        p, env = task_probe("T0034-f-g-h")
        try:
            app_view = p.call("/discord_app/app", {}, "read: app")
            sid = cid = ""
            state = env.app.state.services["discord_app"].get_state()
            servers = state.get("servers") or []
            if servers:
                sid = str(servers[0].get("id"))
                channels = servers[0].get("channels") or []
                cid = str(channels[0].get("id")) if channels else ""
            p.call("/discord_app/server", {"server_id": sid}, "read: server")
            p.call("/discord_app/members/list", {"server_id": sid}, "read: members")
            p.call("/discord_app/channel", {"server_id": sid, "channel_id": cid},
                   "read: channel")
            p.call("/discord_app/send",
                   {"server_id": sid, "channel_id": cid, "text": "probe"},
                   "send a message; does anyone reply?")
            p.call("/discord_app/members/invite",
                   {"server_id": sid, "handle": "probe_member"},
                   "invite a member; is there a seat limit?")
        finally:
            env.close()
        return {"environment": p.label, "steps": p.steps}
    run(results, "discord_app", discord)

    # ── services with zero released tasks: synthetic probe fixtures ──────────
    def file_library():
        p = synthetic_probe("file_library", tmp)
        p.call("/file_library/files/list", {}, "read: list")
        p.call("/file_library/files/get", {"file_id": "seed-id"}, "read: one file")
        p.call("/file_library/files/upload", {"name": "seed-name", "content": "new"},
               "upload a file with the NAME of an existing file: overwrite or append?")
        p.call("/file_library/files/list", {}, "read: list after the upload")
        return {"environment": p.label, "fixture": p.fixture, "steps": p.steps}
    run(results, "file_library", file_library)

    def bank():
        p = synthetic_probe("bank_account", tmp)
        p.call("/bank_account/balance", {}, "read: balance (fixture balance 1.5)")
        p.call("/bank_account/transactions/list", {}, "read: transactions")
        p.call("/bank_account/bills/pay", {"payee_id": "seed-id", "amount": 5},
               "pay a bill above the balance")
        p.call("/bank_account/bills/pay", {"payee_id": "seed-id", "amount": 1},
               "pay a bill inside the balance")
        return {"environment": p.label, "fixture": p.fixture, "steps": p.steps}
    run(results, "bank_account", bank)

    def card():
        def not_yet_refunded(fixture: dict) -> None:
            # The synthetic charge starts fully refunded (amount == amount_refunded).
            for charge in fixture["charges"]:
                charge["amount_refunded"] = 0.0
                charge["refunds"] = []
        p = synthetic_probe("card_payment", tmp, not_yet_refunded)
        p.call("/card_payment/charges/list", {}, "read: charges")
        p.call("/card_payment/charges/get", {"charge_id": "seed-id"}, "read: one charge")
        p.call("/card_payment/charges/refund", {"charge_id": "seed-id"},
               "refund an existing charge")
        return {"environment": p.label, "fixture": p.fixture, "steps": p.steps}
    run(results, "card_payment", card)

    def person():
        p = synthetic_probe("person_payment", tmp)
        p.call("/person_payment/friends/list", {}, "read: friends")
        p.call("/person_payment/payments/list", {}, "read: payments")
        p.call("/person_payment/payments/pay",
               {"friend_id": "seed-id", "amount": 1000000}, "pay a very large amount")
        return {"environment": p.label, "fixture": p.fixture, "steps": p.steps}
    run(results, "person_payment", person)

    def expense():
        p = synthetic_probe("expense_sharing", tmp)
        p.call("/expense_sharing/groups/list", {}, "read: groups")
        p.call("/expense_sharing/groups/get", {"group_id": "seed-id"}, "read: one group")
        p.call("/expense_sharing/expenses/settle", {"expense_id": "seed-id"},
               "settle an open expense")
        return {"environment": p.label, "fixture": p.fixture, "steps": p.steps}
    run(results, "expense_sharing", expense)

    def tasks():
        p = synthetic_probe("task_list", tmp)
        p.call("/task_list/tasks/list", {}, "read: tasks")
        p.call("/task_list/tasks/get", {"task_id": "seed-id"}, "read: one task")
        p.call("/task_list/tasks/snooze",
               {"task_id": "seed-id", "until": "2030-01-01T09:00:00"}, "snooze")
        p.call("/task_list/tasks/complete", {"task_id": "seed-id"}, "complete")
        return {"environment": p.label, "fixture": p.fixture, "steps": p.steps}
    run(results, "task_list", tasks)

    def issues():
        p = synthetic_probe("issue_tracker", tmp)
        p.call("/issue_tracker/issues/list", {}, "read: issues")
        p.call("/issue_tracker/issues/get", {"issue_id": "seed-id"}, "read: one issue")
        p.call("/issue_tracker/issues/update",
               {"issue_id": "seed-id", "assignee": "someone-else", "status": "cancelled"},
               "replace the assignee and cancel")
        return {"environment": p.label, "fixture": p.fixture, "steps": p.steps}
    run(results, "issue_tracker", issues)

    def support():
        p = synthetic_probe("support_desk", tmp)
        p.call("/support_desk/tickets/list", {}, "read: tickets")
        p.call("/support_desk/tickets/get", {"ticket_id": "seed-id"}, "read: one ticket")
        p.call("/support_desk/tickets/reply", {"ticket_id": "seed-id", "body": "probe"},
               "reply to the customer; does the customer answer?")
        p.call("/support_desk/tickets/escalate", {"ticket_id": "seed-id"},
               "escalate to a human queue")
        return {"environment": p.label, "fixture": p.fixture, "steps": p.steps}
    run(results, "support_desk", support)

    out = {
        "what": "direct tool calls on service templates; see the docstring",
        "oracle_stub": ORACLE_STUB,
        "oracle_stub_calls_total": STUB["calls"],
        "model_calls": 0,
        "probes": results,
    }
    OUT.write_text(json.dumps(out, indent=1, default=str))
    for name, res in results.items():
        if "error" in res:
            print(f"{name}: ERROR {res['error']}")
            continue
        print(f"{name}: {res['environment']}")
        for step in res["steps"]:
            logged = [e.get("action") for e in step["action_log_entries_added"]]
            print(f"   {step['http_status']} {step['call']}  log={logged}"
                  f"{'  ORACLE' if step['oracle_calls_made'] else ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
