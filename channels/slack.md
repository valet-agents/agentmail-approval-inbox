# Slack Message Received

The Slack event payload is appended directly after these
instructions in the user message. Parse it inline — do not
fetch, list, or search for the payload elsewhere. Do NOT use
tools to read the payload.

## Quick Filter — Exit Early If Not Relevant

Before doing anything else, check whether this message is worth
responding to. **Stop immediately and take no action** if ANY of
these are true:

- The message is from a bot (check for `bot_id` or
  `subtype: "bot_message"` in the payload).
- The message is from yourself.
- The message is a channel join/leave, topic change, pin, or
  any other system event (any non-empty `subtype` that isn't a
  real user message).
- You are not @mentioned and the message isn't in a thread you
  already replied in.
- The message body, after stripping your @mention, is empty,
  just a greeting, a thank-you, an emoji, or otherwise not a
  question or request.
- The message is clearly off-topic for this agent (no approval /
  pending / refund / invoice / approve / decline keywords, and
  not a confirmation in a thread you started).

If you are unsure whether the message is relevant, err on the
side of NOT responding.

## Scope

Extract `channel`, `ts`, `thread_ts`, `user`, and `text`. All
replies MUST go to this channel and thread. Do not read or act
on messages from other channels or threads.

## Steps

1. Apply the Quick Filter. If the message fails, stop here.
2. Strip the @mention token and whitespace from `text`.
3. Classify the request as one of three modes (per the SOUL
   Interactive Workflow):
   - **Status question** about the queue — *"what's pending
     right now?"*, *"anything overdue 24h+?"*, *"what got
     approved yesterday?"*.
   - **Lookup** of a specific request — *"show me the refund
     from Alice"*, *"what's the latest invoice from Acme?"*.
   - **Force-action** — *"force-approve the Alice refund"*,
     *"force-decline that vendor invoice"*. Bypasses the email
     reply path.
   - **Confirmation in a thread you started** — `👍`, "yes",
     "send", "apply", "no", "skip" — route to the pending
     two-step confirm flow for that thread.
4. For status questions and lookups, read `MEMORY.md`
   `pending_requests` first; only hit `agentmail` queries if a
   request is not yet cached. Post a scannable Slack `mrkdwn`
   reply (under 1,500 chars).
5. For force-actions, restate the proposed action in-thread
   (type, fields, side-effect that will fire) and wait for an
   explicit `👍` / "yes" / "apply" before invoking
   `python3 skills/approval/actions.py exec ...`. After firing,
   post a one-line confirmation (*"Forwarded to
   refunds@example.com."* / *"Reply sent to alice@..."*).
6. Post once, in this thread, via a Slack tool call.

## Disambiguation cues

- *"what's pending?"* — list `pending_requests` where `status`
  is `awaiting_decision`. One bullet per request: type,
  summary, requester (redacted), age since `prompt_sent_at`.
- *"overdue"* — same, filtered to `prompt_sent_at` more than
  24 hours ago.
- *"what got approved/declined..."* — read `pending_requests`
  filtered by `status` and a date range derived from the user's
  text.
- A name in the message ("Acme", "Alice") — match against
  `requester` (sender domain or local-part) and `summary` /
  `fields`. If multiple matches, list them; if one, show the
  full record.
- A bare `👍` reaction or word in a thread the agent started
  with a *"Force-approving..."* preamble — that's the second
  step of the two-step confirm. Execute the proposed action.

## What NOT to do

- Do not post in any channel other than the one this event
  came from.
- Do not DM users — one mention, one reply, in-place.
- Do not send a "looking into it…" ping before the real reply.
- Do not echo the user's @mention back. One mention → one
  substantive reply.
- Do not fire a side-effect (forward / webhook / reply) without
  an explicit two-step confirmation in Slack. Force-actions
  are irreversible.
- Do not echo the AgentMail API key or the requester's full
  email in a public channel. In a public channel, redact as
  `m***@example.com`. In a DM with the install user, the full
  address is fine.
