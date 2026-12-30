# Connect an agent (MCP)

AI agents, Claude Code among them, can read the library through the
[Model Context Protocol](https://modelcontextprotocol.io) and do some of what a meeting's page
does, never deleting anything: name its voices, rename it, mark its action items, or have it
transcribed, its voices told apart or its summary written again. This page is for whoever connects
one: how to let it in, what it can do, and who gets in.

> [!WARNING]
> An agent reads whatever it asks for, and one that runs a cloud model sends that to its provider:
> making the token is that choice. It is off until you make one.

An agent reaches the tools at `/mcp`, on the server's own port, with the agent token, from any
machine, this one too; a web page of another site never does.

```mermaid
flowchart TD
    A["An agent: POST /mcp with its token"] --> B["From another site's web page?"]
    B -- "yes" --> X1["403"]
    B -- "no" --> C["Has a token been made?"]
    C -- "no" --> X2["404"]
    C -- "yes" --> D["Is it the right token?"]
    D -- "no" --> X3["401, slowed down"]
    D -- "yes" --> T["The tools, on the library"]
```

## Let an agent in

1. Open Settings › Phone and agents (Settings › Agents on a server with pairing off) and press
   **Let agents in**. That makes a token for them.
2. The same place shows the address, the token and a command to paste. For Claude Code:

   ```sh
   claude mcp add --transport http audiocool https://this-server:8765/mcp --header "Authorization: Bearer <token>"
   ```

   The same for a project's `.mcp.json`:

   ```json
   {"mcpServers": {"audiocool": {"type": "http", "url": "https://this-server:8765/mcp",
                                 "headers": {"Authorization": "Bearer <token>"}}}}
   ```

3. Where the server serves HTTPS with a certificate made here (`--https-self-signed`), the
   agent's computer has to trust that certificate first: Settings offers it for download
   (`audiocool-certificate.pem`), and Claude Code takes it from `NODE_EXTRA_CA_CERTS`:

   ```sh
   NODE_EXTRA_CA_CERTS=~/Downloads/audiocool-certificate.pem claude
   ```

**New token…** in the same place makes a new token (the old one stops working), and **Let no agent
in…** lets no agent in any more.

## Check that it worked

Ask for the tools (with `--cacert audiocool-certificate.pem` for a certificate made here):

```sh
curl -s https://this-server:8765/mcp -H "Authorization: Bearer <token>" \
  -d '{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}'
```

## The tools

Seven tools read (`list_meetings`, `get_meeting`, `get_transcript`, `search`,
`list_action_items`, `list_people`, `list_jobs`) and six change something or start a job
(`name_speaker`, `rename_meeting`, `mark_action_item`, `summarize`, `transcribe`,
`tell_voices_apart`). Nothing deletes.

<details><summary>Every tool, what it takes and gives</summary>

Nothing deletes, and the tools say so to the agent: `readOnlyHint` is true on those that only read,
and `destructiveHint` is false on all of them. `meeting` is a meeting's id, as `list_meetings` or
`search` gives it; a day is `"2026-12-08"`, in the server's time zone; a moment is `"12:34"`,
`"1:02:03"` or seconds.

| Tool | Reads or does | Takes |
|---|---|---|
| `list_meetings` | the meetings, newest first, each with its id, title, date, length, people, the start of its summary and how many action items | `query` (words), `person`, `since`, `until`, `limit` (1–200, 20) |
| `get_meeting` | the speakers (the name each voice goes by, where it came from, its share of the speaking), the summary with its topics, decisions, open questions and action items (id, owners, due date, moment, quote, whether the transcript bears it out, whether it is marked as done), the notes, the page's address | `meeting` |
| `get_transcript` | a line for each speaker's turn, `[12:34] Name: words`, in pages (the answer says where the next starts) | `meeting`, `start`, `end`, `speaker`, `recording` (1, 2, ...), `max_lines` (1–3000, 600) |
| `search` | the library's search, each hit with its meeting, its kind, moment and speaker; the words on slides are among what it searches (kind `slide`) | `query`, `limit` (1–300, 30) |
| `list_action_items` | the action items of many meetings at once | `owner` (or `nobody`), `done` (true: marked as done; false: still to do), `since`, `until`, `include_possible` (those the transcript doesn't bear out), `limit` (1–500, 100) |
| `list_people` | the voice library and the names in the meetings, each person with their prints, their samples and whether they are recognized (`samples` and `recognized`) | nothing |
| `list_jobs` | what the server is doing | `limit` (1–300, 30) |
| `name_speaker` | names a voice, as the session page does; with `remember` its voice goes into the voice library, and the answer also says what was kept, `keptAs` `voiceprint` or `sample`, and where the person stands, `recognized`, `voiceSeconds` of the `neededSeconds` ([voices.md](voices.md#the-voice-library)) | `meeting`, `speaker` (voice number or its name now), `name`, `remember` |
| `rename_meeting` | gives it another title | `meeting`, `title` |
| `mark_action_item` | marks an action item as done, or not done after all | `meeting`, `item`, `done` (true) |
| `summarize` | has the summary written (again): a job | `meeting` |
| `transcribe` | transcribes its recordings again: a job | `meeting`, `model` (the default if left out) |
| `tell_voices_apart` | has the model that tells voices apart run: a job | `meeting` |

How much each speaker spoke, in `get_meeting`, is told on a server people sign in to only to an
admin's agent ([spaces.md](spaces.md)). There, an agent also reads the meetings others share with
its owner and those of its owner's teams (their ids are `<space>/<id>`), and changes none of those
([sharing.md](sharing.md#agents-and-the-phone)).

</details>

## The protocol

Streamable HTTP in its simplest form, at `/mcp` on the server's port.

<details><summary>Requests, answers and methods</summary>

| Request | Answer |
|---|---|
| `POST` of one JSON-RPC 2.0 message, or a list of them | JSON |
| a notification (or a list of nothing else) | `202`, no body |
| `GET` (an event stream) or `DELETE` (a session) | refused, as there is neither: `405 {"error": "POST JSON-RPC messages here"}` |
| a body that isn't JSON | `400`, JSON-RPC error -32700 |

Methods: `initialize` (versions 2025-06-18, 2025-03-26 and 2024-11-05; another asked for gets the
newest), `ping`, `tools/list`, `tools/call`. A tool that can't do what is asked says why in its
result (`isError`); an unknown tool or method is a JSON-RPC error.

</details>

## Who gets in

The agent token, apart from the phone's pairing code, is needed from every machine, this one too;
`/mcp` answers machines on the network the way the [phone API](api-phone.md) does, and wrong tokens
are slowed down as wrong pairing codes are. A web page can't use it.

<details><summary>The answers to an agent that isn't let in</summary>

| Answer | When |
|---|---|
| `404` "agents aren't let in here" | no token has been made |
| `401 {"error": "missing or wrong agent token"}` | no token sent, or a wrong one |
| `403 {"error": "no web page may use /mcp"}` | an `Origin` that isn't this server's |

</details>

On a server people sign in to, the token is the person's own agent token, or a token from the
provider, and opens only their space; their agent token lapses as their pairing code does, and an
admin can take it back ([spaces.md](spaces.md#codes-that-lapse)). Pairing off
([hosting.md](hosting.md#without-phones)) leaves agents as they are.

## See also

- [Phone API](api-phone.md): the phone's routes, on the same port.
- [Host AudioCool Desktop on a server](hosting.md): HTTPS and the server's address.
- [Who is who](voices.md): the voice library that `name_speaker` remembers into.
- [The recap](recap.md): the summaries and action items the tools read.
