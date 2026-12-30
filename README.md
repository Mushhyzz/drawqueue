![DrawQueue — a self-hosted queue for giveaway discovery and review](docs/cover.svg)

<p align="center">
  <strong>English guide</strong> · <a href="#quick-start">Quick start</a> · <a href="#connect-an-assistant">MCP setup</a> · <a href="docs/playbook.md">Assistant playbook</a>
</p>

# DrawQueue

You find the same giveaway in a newsletter, a community post and a search result. Your assistant opens the form, then the connection drops. **Should it try again?**

DrawQueue remembers where the work stopped. A page that was still being read can return to the queue. A campaign that might already have received an entry goes to human review.

| | What you get |
|---|---|
| 🗂️ **Persistent inbox** | A local SQLite file shared by your assistant sessions. |
| 🧭 **Priorities** | In each full batch, four picks follow the score and one explores the remaining pool. |
| 🔒 **Duplicate checks** | A page URL filters repeat discoveries. A campaign key catches different pages for the same draw. |
| 🧾 **Evidence tracking** | Count an entry only after a client reports a success screen or a confirmation email. |
| 🔌 **Six MCP tools** | Connect a local assistant over standard input and output. No HTTP port or cloud account required. |

## Quick start

Run a simulated draw with two fictional prizes. Python 3.11+ is enough. The demo uses a temporary database and makes no network requests.

```bash
git clone https://github.com/Mushhyzz/drawqueue.git
cd drawqueue
python3 drawqueue.py
python3 -m unittest -v
```

```text
Claimed: Studio headphones and Game bundle
Simulated results: {'confirmed': 1, 'review': 1}
```

## How the pieces fit together

```mermaid
flowchart LR
    A["Public links or feeds"] --> B["Your assistant"]
    B <-->|Local MCP| C["DrawQueue"]
    C <--> D[("SQLite")]
    B --> E["Official rules"]
    E --> F{"Eligible and allowed?"}
    F -->|Unclear| G["Human review"]
    F -->|Yes| H["Reserve campaign"]
    H --> I["User or authorized client"]
    I -->|Reported evidence| C
    style C fill:#23386b,color:#fff,stroke:#88aaff
    style G fill:#ffe4ad,color:#432b00,stroke:#dc9a27
```

This public edition implements the local queue and MCP adapter. Discovery, browsing, form submission, email verification, scheduling and push notifications belong to the client. The server never opens a link or reads your inbox. It records the evidence category supplied by the client and cannot verify that evidence itself.

## Connect an assistant

Install the optional adapter in a virtual environment. From the repository directory on macOS or Linux, run the following commands.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
pwd
```

In a client that supports local MCP servers, replace both occurrences of `/absolute/path/drawqueue` with the directory printed by `pwd`. The client starts the server.

```json
{
  "mcpServers": {
    "drawqueue": {
      "command": "/absolute/path/drawqueue/.venv/bin/python",
      "args": ["/absolute/path/drawqueue/server.py"]
    }
  }
}
```

Try this first in a fresh database.

> Add https://example.org/demo as “Demo draw” with score 75. Claim one item, mark it for review, then show the review list. Do not visit any website.

The example stays in `data/queue.db`. Use the [assistant playbook](docs/playbook.md) to plan a real review session.

## What happens after a crash?

```mermaid
stateDiagram-v2
    [*] --> Ready
    Ready --> Leased : claim
    Leased --> Ready : timeout before third attempt
    Leased --> Review : third timeout or manual review
    Leased --> Skipped : skip or duplicate campaign
    Leased --> Reserved : unique campaign key
    Reserved --> Confirmed : reported evidence
    Reserved --> Review : timeout or uncertain outcome
    Confirmed --> [*]
    Skipped --> [*]
```

A reading lease lasts **15 minutes**. Reservation starts a **30-minute** window. Expiry is processed on the next claim, reservation, outcome, review or status call. Review is a holding area with no automatic resubmission. A stable key matters because two different keys for one draw can defeat deduplication.

| Tool | Example input | Result |
|---|---|---|
| `enqueue` | `url, title, score` | Adds a public page once |
| `claim` | `limit=5` | Returns up to five leased items |
| `reserve` | `lease, campaign="studio:headphones:01"` | Returns true once per unique key |
| `finish` | `lease, outcome="review"` | Closes a lease |
| `status` | No arguments | Counts current states |
| `review` | No arguments | Lists unresolved items |

## Privacy and responsible use

- Use public URLs and short public titles only. Never include contact details, credentials, referral codes, private links or message bodies. Input checks are limited.
- The database is local and unencrypted. Keep it on a protected disk. Only grant trusted clients access to this process.
- Check the organizer’s rules, eligibility, deadline and entry limits. Stop when automation is prohibited, verification is unclear or a human challenge appears.
- Keep marketing opt-ins, account creation and external submissions under separate user control.

## Running it on a home server

Run the MCP client and server on the same host with persistent local storage. A scheduler can ask the assistant to review a batch periodically. For a larger setup, see the [deployment sketch and reliability checklist](docs/playbook.md#home-server-design).

