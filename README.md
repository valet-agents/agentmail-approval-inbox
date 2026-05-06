<p align="center">
  <img src="https://agentmail.to/favicon.ico" alt="AgentMail" height="64" />
</p>

# AgentMail Approval Inbox

Configure once: which request types you care about, which fields to extract, what to fire on approve. Then approve everything from email — one tap.

## Prerequisites
- An [AgentMail](https://agentmail.to) account (mint an API key in the dashboard)
- A Slack workspace where you can install the agent's bot and invite it to one channel
- The ability to subscribe an AgentMail webhook to a public URL (the agent's webhook URL is provisioned automatically — you'll paste it into one CLI command after deploy)
- A YAML config that defines your request types — start from [`skills/approval/types.example.yaml`](skills/approval/types.example.yaml)

<table>
  <tr>
    <td><strong>CHANNELS</strong></td>
    <td><code>slack</code> · <code>webhook</code></td>
  </tr>
  <tr>
    <td><strong>CONNECTORS</strong></td>
    <td><code>agentmail</code></td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <br />
      <a href="https://valet.dev/deploy?from=github.com/valet-agents/agentmail-approval-inbox">
        <img src="https://raw.githubusercontent.com/valet-agents/agentmail-approval-inbox/main/.github/deploy-button.svg" alt="Deploy Agent →" height="40" />
      </a>
      <br /><br />
    </td>
  </tr>
</table>

## How it works

1. AgentMail fires a webhook on every `message.received` event in the agent's dedicated inbox.
2. The agent matches the email against the request types you configured in YAML — refunds, vendor invoices, expense reports, hiring decisions, anything. If nothing matches, it's silently discarded.
3. For a match, it extracts the structured fields you defined (verbatim from the email — never invented), then emails YOU a one-paragraph approval prompt: subject summarizes what's at stake, body lists the fields, footer says *"Reply approve / decline / defer 7d / edit: <changes>"*.
4. You reply with one word. The agent parses it, looks up the YAML's configured action, and fires it: forward the original email, POST to a webhook, or send a templated reply (with `{field}` interpolation) to the requester. The original requester sees the resolution in-thread.
5. Anytime, @mention the agent's Slack bot to ask what's pending, look up a specific request, or force-approve / force-decline from Slack with a two-step confirm.

## Credits

Ported from the original [AgentMail Approval Inbox](https://github.com/agentmail-to/agentmail-approval-inbox) template by AgentMail. MIT-licensed.
