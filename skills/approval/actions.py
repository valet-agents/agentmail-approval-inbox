#!/usr/bin/env python3
# Originally vendored from agentmail-to/agentmail-approval-inbox (MIT).
# The upstream `fire()` helper below is preserved for reference. The
# Valet port no longer reads a YAML config — instead, the agent reads
# `skills/approval/types.md` directly, interpolates `{field}`
# placeholders against the stored fields dict, and shells out to this
# script with fully-resolved action params.
#
# CLI shape:
#
#   # forward action
#   python3 skills/approval/actions.py exec \
#     --action forward \
#     --inbox approve@<sub>.agentmail.to \
#     --source-message-id msg_XXX \
#     --to refunds@example.com \
#     --subject "Refund approved: alice@customer.example" \
#     --body "Refund of $49 approved for alice@customer.example. ..."
#
#   # reply action (templated reply on the original requester's thread)
#   python3 skills/approval/actions.py exec \
#     --action reply \
#     --inbox approve@<sub>.agentmail.to \
#     --source-message-id msg_XXX \
#     --body "Sorry — we can't process this refund. ..."
#
#   # webhook action
#   python3 skills/approval/actions.py exec \
#     --action webhook \
#     --url https://internal.example.com/refund \
#     --json '{"customer_email": "alice@...", "amount": "$49"}'
#
# Output: JSON list of human-readable confirmation strings on stdout.
"""
Side-effect actions that fire after the user decides on a request.

Three action shapes are supported:
  forward — forward the original email to a target address with a
            templated subject and body
  reply   — send a templated reply on the original requester's thread
  webhook — POST a JSON payload to a configured URL
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request


def _interpolate(template: str, fields: dict) -> str:
    """Replace {key} with fields[key], unbraced for missing keys."""
    def replace(m):
        key = m.group(1)
        return str(fields.get(key, "")) or "(unspecified)"
    return re.sub(r"\{(\w+)\}", replace, template)


def _post_webhook(url: str, payload: dict) -> bool:
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10):
            pass
        return True
    except Exception as e:
        print(f"  ! webhook failed: {e}")
        return False


def _post_webhook_raw(url: str, body: str) -> bool:
    """POST a raw string body (already interpolated by the agent)."""
    try:
        req = urllib.request.Request(
            url,
            data=body.encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10):
            pass
        return True
    except Exception as e:
        print(f"  ! webhook failed: {e}")
        return False


def fire(*, agentmail_client, inbox, request_row: dict, type_config,
         decision: str, decision_args: dict | None = None) -> list[str]:
    """Run the configured side-effect actions for the decision.
    Preserved for reference / programmatic embedding. The Valet agent
    does not call this — see the CLI below."""
    actions_block = type_config.approve if decision == "approve" else type_config.decline
    fields = json.loads(request_row.get("fields_json", "{}") or "{}")
    confirmations: list[str] = []

    forward_to = actions_block.get("forward_to")
    if forward_to:
        try:
            agentmail_client.inboxes.messages.forward(
                inbox.inbox_id, request_row["source_message_id"],
                to=[forward_to],
                text=(
                    f"[Approval inbox - {decision.upper()}]\n\n"
                    f"Type: {request_row['type']}\n"
                    f"Summary: {request_row['summary']}\n"
                    f"Decided by: {decision}\n\n"
                    f"Fields: {json.dumps(fields, indent=2)}\n\n"
                    f"Original email forwarded below."
                ),
            )
            confirmations.append(f"forwarded to {forward_to}")
        except Exception as e:
            print(f"  ! forward failed: {e}")
            confirmations.append(f"forward to {forward_to} FAILED ({e})")

    webhook = actions_block.get("webhook")
    if webhook:
        ok = _post_webhook(webhook, {
            "request_id": request_row["id"],
            "type": request_row["type"],
            "decision": decision,
            "summary": request_row["summary"],
            "fields": fields,
            "source_sender": request_row.get("source_sender", ""),
            "decided_text": (decision_args or {}).get("text", ""),
        })
        confirmations.append(f"webhook {'fired' if ok else 'FAILED'}")

    reply_template = actions_block.get("reply_to_sender")
    if reply_template:
        sender = request_row.get("source_sender", "")
        if not sender:
            confirmations.append("reply_to_sender skipped (no source sender on record)")
        else:
            try:
                merged = {**fields,
                          "decision": decision,
                          "reason": (decision_args or {}).get("reason", ""),
                          "changes_text": (decision_args or {}).get("changes_text", "")}
                body = _interpolate(reply_template, merged)
                agentmail_client.inboxes.messages.reply(
                    inbox.inbox_id, request_row["source_message_id"],
                    text=body,
                )
                confirmations.append(f"replied to {sender}")
            except Exception as e:
                print(f"  ! reply_to_sender failed: {e}")
                confirmations.append(f"reply to {sender} FAILED ({e})")

    if not confirmations:
        confirmations.append("(no side-effect actions configured for this decision)")

    return confirmations


# ---------------------------------------------------------------------------
# CLI shim — the agent shells out here.
#
# The agent reads `skills/approval/types.md`, picks the action shape, and
# interpolates `{field}` placeholders before invoking this script. We just
# execute the fully-resolved action against the `agentmail` CLI on PATH
# (forward / reply) or via stdlib (webhook).
# ---------------------------------------------------------------------------

def _agentmail_forward(*, inbox: str, source_message_id: str,
                       to: str, subject: str, body: str) -> tuple[bool, str]:
    import os
    import subprocess
    try:
        env = {**os.environ, "PAGER": "cat"}
        argv = [
            "agentmail", "--format", "json", "messages", "forward",
            "--inbox", inbox,
            "--id", source_message_id,
            "--to", to,
            "--text", body,
        ]
        if subject:
            argv += ["--subject", subject]
        subprocess.run(
            argv,
            check=True, capture_output=True, text=True, env=env,
        )
        return True, ""
    except FileNotFoundError:
        return False, "agentmail CLI not found on PATH"
    except subprocess.CalledProcessError as e:
        return False, (e.stderr or e.stdout or str(e)).strip()


def _agentmail_reply(*, inbox: str, source_message_id: str,
                     text: str) -> tuple[bool, str]:
    import os
    import subprocess
    try:
        env = {**os.environ, "PAGER": "cat"}
        subprocess.run(
            [
                "agentmail", "--format", "json", "messages", "reply",
                "--inbox", inbox,
                "--id", source_message_id,
                "--text", text,
            ],
            check=True, capture_output=True, text=True, env=env,
        )
        return True, ""
    except FileNotFoundError:
        return False, "agentmail CLI not found on PATH"
    except subprocess.CalledProcessError as e:
        return False, (e.stderr or e.stdout or str(e)).strip()


def _exec_forward(args) -> list[str]:
    if not args.to:
        return ["forward FAILED (missing --to)"]
    if not args.inbox:
        return ["forward FAILED (missing --inbox)"]
    if not args.source_message_id:
        return ["forward FAILED (missing --source-message-id)"]
    ok, err = _agentmail_forward(
        inbox=args.inbox,
        source_message_id=args.source_message_id,
        to=args.to,
        subject=args.subject or "",
        body=args.body or "",
    )
    if ok:
        return [f"forwarded to {args.to}"]
    return [f"forward to {args.to} FAILED ({err})"]


def _exec_reply(args) -> list[str]:
    if not args.inbox:
        return ["reply FAILED (missing --inbox)"]
    if not args.source_message_id:
        return ["reply FAILED (missing --source-message-id)"]
    if not args.body:
        return ["reply FAILED (missing --body)"]
    ok, err = _agentmail_reply(
        inbox=args.inbox,
        source_message_id=args.source_message_id,
        text=args.body,
    )
    if ok:
        return ["replied to original requester"]
    return [f"reply to original requester FAILED ({err})"]


def _exec_webhook(args) -> list[str]:
    if not args.url:
        return ["webhook FAILED (missing --url)"]
    if args.json:
        ok = _post_webhook_raw(args.url, args.json)
    else:
        ok = _post_webhook_raw(args.url, "{}")
    return [f"webhook {'fired' if ok else 'FAILED'}"]


def _main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description=(
            "Fire a fully-resolved approval-inbox side-effect action. "
            "The agent reads skills/approval/types.md, interpolates "
            "{field} placeholders, then invokes this script with the "
            "resolved flags."
        ),
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_exec = sub.add_parser("exec", help="Fire a side-effect action.")
    p_exec.add_argument(
        "--action", required=True, choices=["forward", "reply", "webhook"],
        help="Which action shape to fire.",
    )
    p_exec.add_argument(
        "--inbox", default="",
        help=(
            "The agent's inbox email or inbox_id (passed to `agentmail`). "
            "Required for forward and reply."
        ),
    )
    p_exec.add_argument(
        "--source-message-id", default="",
        help=(
            "The original requester's message id. Required for forward and "
            "reply."
        ),
    )
    p_exec.add_argument(
        "--to", default="",
        help="Forward target email address. Required for forward.",
    )
    p_exec.add_argument(
        "--subject", default="",
        help="Subject line for the forward note (forward action only).",
    )
    p_exec.add_argument(
        "--body", default="",
        help=(
            "Forward note body (forward action) or reply body (reply "
            "action). The agent has already interpolated {field} "
            "placeholders before passing this in."
        ),
    )
    p_exec.add_argument(
        "--url", default="",
        help="Webhook target URL. Required for webhook.",
    )
    p_exec.add_argument(
        "--json", default="",
        help=(
            "JSON body to POST (webhook action). The agent has already "
            "interpolated any {field} placeholders before passing this in."
        ),
    )

    args = parser.parse_args()

    if args.cmd == "exec":
        if args.action == "forward":
            confirmations = _exec_forward(args)
        elif args.action == "reply":
            confirmations = _exec_reply(args)
        elif args.action == "webhook":
            confirmations = _exec_webhook(args)
        else:
            confirmations = [f"unknown action {args.action!r}"]
        print(json.dumps(confirmations, indent=2))
        return


if __name__ == "__main__":
    _main()
