# Job tracker agent

A small AI agent that keeps track of your job applications. You write in normal
language, and it decides which tool to use:

```
You: Acme invited me for an interview
  Allow update status (company: Acme, status: interview)? [y/N] y
Agent: Done. Acme is now marked as interview.
```

(This shows what to expect. The exact wording changes.)

## How it works

1. You send a message. Claude gets it with a list of four tools.
2. Claude either answers, or asks to run one or more tools.
3. The program runs them and sends the results back to Claude.
4. Steps 2 and 3 repeat until Claude can answer, up to 10 times.

| Tool | What it does | Asks you first |
|---|---|---|
| `list_applications` | Shows saved applications | No |
| `find_follow_ups` | Finds those with no reply after some days | No |
| `add_application` | Saves a new one | Yes |
| `update_status` | Changes the status | Yes |

`tracker.py` stores the data in SQLite, `agent.py` holds the tools and the loop,
and `main.py` is the chat.

## Safety choices

- **You approve every change.** The check is in the code, not only in the prompt,
  so the model cannot skip it.
- **It stops after 10 steps**, so a confused agent cannot run up a bill.
- **Replies that were cut short never run a tool**, because the input may be incomplete.
- **Errors go back to Claude** as text, so it can explain them.

## Run it

You need Python 3.10 or newer.

```bash
pip install -r requirements.txt
python main.py
```

`python main.py --list` shows the saved applications without using any AI.

## Set up Claude

The chat uses the Claude API, which costs money. Your messages and the
applications the agent looks up are sent to Claude.

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

Set `CLAUDE_MODEL` to use a different Claude model. Never put a key in the code
or on GitHub.

## Run the tests

```bash
python -m unittest discover tests
```

The tests use a stand-in for Claude, so they need no internet, account or key.

## Limits

- It does not read your email or job sites. You tell it what happened.
- It forgets the conversation when you close it. The applications stay saved.
- It cannot delete an application. Mark it as withdrawn instead.
