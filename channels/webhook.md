# AgentMail Webhook (`message.received`)

The webhook payload is appended directly after these instructions
in the user message. Parse it inline — do not refetch the message
via the API. The payload is a JSON object with at least
`event_type: "message.received"` and `message: { ... }`.

## Quick Filter — Exit Early If Not Relevant

Before doing anything else, check whether this event is worth
acting on. **Stop immediately and take no action** if ANY of
these are true:

- `event_type` is anything other than `message.received`.
- `message.from` matches the agent's own inbox address (echo /
  loop guard — sent mail occasionally re-fires).
- The message has an out-of-office indicator (the `auto-replied`
  header, an `Auto-Submitted: auto-replied` value, or a body
  matching the OOO regex below).
- The message is a delivery-failure bounce (`mailer-daemon@`,
  `postmaster@`, or `Subject: Undelivered Mail Returned to
  Sender`).
- A pending request keyed by `message.message_id` already
  exists in `MEMORY.md` `pending_requests` AND its status is
  not `awaiting_decision` (this is a duplicate fire on a
  closed request).
- The body, after stripping signature and quoted-reply blocks,
  is empty or contains nothing schedulable (a thank-you, a
  one-word "ok", a pure forward with no instruction).

If you are unsure whether the message is relevant, err on the
side of NOT acting. Slack's `what's pending?` is the recovery —
better to skip one and surface it on demand than to fire a
side-effect on noise.

OOO regex (case-insensitive, match anywhere in the body):
`out of (the )?office|on vacation|away from email|out until|annual leave`.

## Bifurcate by sender

After the Quick Filter passes, check `message.from`:

- **`message.from` matches the Approver email value (from the
  Configuration section at the top of SOUL.md) AND
  `message.thread_id` matches one of `MEMORY.md`
  `pending_requests[*].prompt_thread_id`** → **Approval-reply
  mode** (SOUL Phase 4).
- **`message.from` matches the Approver email value but the
  thread is NOT one we started** → conversational noise. Stop.
- **Anyone else** → **Inbound-request mode** (SOUL Phase 3).

## Steps — Inbound-request mode

1. Resolve the inbox: read `MEMORY.md` `inbox_id`. If unset,
   run the agentmail discovery flow (see
   `skills/agentmail/SKILL.md`) and cache.
2. Read `skills/approval/types.md` for the type definitions —
   each `## Heading` is one type with **Match:**, **Extract:**,
   **On approve:**, and (optional) **On decline:** blocks.
3. Match sender + subject + body against each type's **Match:**
   description in plain language. Pick the closest match. If no
   type matches confidently, mark the message read and stop —
   do NOT email the approver.
4. Extract the matched type's **Extract:** fields from the
   email body. Empty string for absent values; never invent.
5. Compose a one-line summary (≤100 chars).
6. Email the Approver email value (from the Configuration
   section at the top of SOUL.md) the approval prompt as a NEW
   thread (use `agentmail messages send`, not `messages reply`).
   Subject: `[approve] <summary>`. Body: type + summary + the
   extracted fields list + the decision prompt.
7. Write the request to `MEMORY.md` `pending_requests` keyed by
   the original `message_id`. Include `prompt_thread_id` so the
   approval-reply branch can find this request later.
8. Mark the original inbound message read.

## Steps — Approval-reply mode

1. Look up the pending request by mapping
   `message.thread_id` → `pending_requests[*].prompt_thread_id`.
2. Parse the approver's reply text:
   `echo "$REPLY_TEXT" | python3 skills/approval/reply_parser.py`.
   Output JSON: `{"decision": "approve|decline|defer|changes|unknown", ...}`.
3. If `decision: unknown`, reply once on the prompt thread
   asking the approver to clarify, and stop. Do NOT fire any
   side-effect.
4. If `decision: defer`, update status to `deferred` and stop.
5. If `decision: changes`, reply asking which fields to revise
   (the upstream parser captures `changes_text`); stop without
   firing a side-effect.
6. If `decision: approve` or `decline`, re-read
   `skills/approval/types.md`, find the matched type's
   **On approve:** (or **On decline:**) instructions,
   interpolate `{field}` placeholders against the stored fields
   dict, and fire the configured side-effect via
   `python3 skills/approval/actions.py exec --action <forward|reply|webhook> ...`
   with the constructed flags. The agent IS the parser; the
   script is just the executor for forward / webhook POST /
   templated reply.
7. Update `MEMORY.md` `pending_requests[<msg_id>].status`.
8. Reply once on the prompt thread acknowledging what fired.

## What NOT to do

- Do not refetch the inbound message body — it's already in
  the payload.
- Do not list the entire inbox; scope each query to the thread
  for this event.
- Do not send a status update to Slack on every webhook fire.
  Slack visibility is on-demand.
- Do not retry on transient failures inside the webhook handler.
  The next webhook (or the user's "what's pending?" check) is
  the recovery.
- Do not echo the AgentMail API key or any approver-only secret
  in any reply.
