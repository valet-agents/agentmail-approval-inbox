# AgentMail Approval Inbox — Request Types

This file is the source of truth for the request types this agent
handles. The agent reads it directly as part of its prompt context
on every fire — there is no parser. Edit this file before deploy,
or any time after, and the next webhook fire will pick up your
changes.

## How to add a new type

Each type is a `## Heading`. Below the heading, four labeled
sections appear in any order:

- **Match:** Plain English description of when this type applies.
  The agent matches inbound email senders, subjects, and bodies
  against this description using its own classification ability —
  no regex, no keyword list. Be specific.
- **Extract:** A bulleted list of fields the agent should pull
  from the email body. Each becomes a key in `MEMORY.md`
  `pending_requests[*].fields` and a `{field}` placeholder
  available to the action templates below. The agent emits `""`
  for absent fields rather than guessing.
- **On approve:** Action instructions in plain English. Three
  shapes the agent recognizes:
  - `Forward to ADDR with subject "..." and body "..."` — forwards
    the original email to the configured address with the templated
    note.
  - `Reply to the requester: "..."` — replies on the original
    requester's thread with the templated body.
  - `POST to URL with JSON body "..."` — fires a webhook.
  Field names in `{braces}` are interpolated at action time from
  the **Extract:** values plus `{decision}`, `{reason}`, and
  `{changes_text}`.
- **On decline:** Optional decline action, same three shapes as
  **On approve:**. If absent, decline is recorded silently and
  no side-effect fires.

If no type in this file matches an inbound email, the agent
discards it silently — no approval prompt is sent.

The two examples below ship as starters. Replace or extend them
to match your queue.

## Refund request

**Match:** Emails about refunds, charge disputes, duplicate
charges, cancelled orders, or "want my money back" sentiment from
a customer.

**Extract:**
- customer_email
- amount
- reason

**On approve:** Forward to refunds@example.com with subject
"Refund approved: {customer_email}" and body
"Refund of {amount} approved for {customer_email}. Reason: {reason}."

**On decline:** Reply to the requester:
"Sorry — we can't process this refund. {reason_text}"

## Travel approval

**Match:** Requests to book flights, hotels, conferences, or
off-sites for a specific date or date range. Usually from an
internal employee asking the approver to greenlight a trip.

**Extract:**
- requester_name
- destination
- dates
- estimated_cost

**On approve:** Reply to the requester:
"Approved — {requester_name}'s trip to {destination} on {dates}
(estimated {estimated_cost}). Forward this to travel ops to book."

**On decline:** Reply to the requester:
"Holding off on {destination} for {dates}. {reason_text}"
