# 101 examples: weak -> better

Drawn from the pi-graft explainer. Illustrative; verify every name and number against the real project.

## Lead

Weak: `"pi-graft is a powerful, seamless context management solution for modern AI workflows."`

Better:
```json
"lead": [
  "**pi-graft** keeps long Pi coding sessions going past the context limit. Instead of asking a model to summarize the conversation and then throwing the turns away, it records structured notes while you work and compiles a smaller session that already contains a brief, fresh reads of the files that matter, and your last few exchanges word for word.",
  "Nothing in the old session is rewritten or deleted."
]
```
Says what it does, how, and one guarantee. No adjectives.

## Key term

Weak: `{"q": "Ledger", "a": "The ledger component."}`

Better:
```json
{"q": "What is \"the ledger\"?", "a": "pi-graft's notes, stored as structured session entries rather than chat messages. The model never sees them, so they spend no context."}
```
Question form; answer = definition + why it matters.

## Step

Weak: `{"name": "Processing", "body": "Data is processed efficiently."}`

Better:
```json
{"name": "record", "body": "Code merges the delta into the previous notes - earlier statements are copied forward verbatim - and appends one `pi-graft.v1` entry to the parent session."}
```
Short verb name; body names the mechanism and the artifact.

## Part (What / How / Why)

Weak:
```json
{"name": "Utils", "file": "src/", "what": "Helper functions.", "how": ["Various helpers."], "why": "Code reuse."}
```

Better:
```json
{
  "name": "Hooks and triggers",
  "file": "src/index.ts",
  "tools": ["turn_end", "agent_settled", "session_shutdown"],
  "what": "pi-graft is not a background daemon. It is a set of Pi event handlers. Each one asks: how full is the window, and is this a safe boundary?",
  "how": [
    "Usage decides the work: notes from **10%** when the assistant settles; a fork from **20%** idle.",
    "No extraction while a tool call is unresolved."
  ],
  "why": "The expensive mistakes here are timing mistakes: interrupting a tool call or paying a cold prefill. Thresholds keep the work on safe, cheap boundaries."
}
```
What = job. How = thresholds/order/guards from code. Why = failure prevented.

## Principle

Weak: `{"tag": "quality", "name": "Robust", "body": "The system is reliable."}`

Better:
```json
{"tag": "INV-GRAFT-003", "name": "Fail open, never block Pi", "body": "Hooks, config loading and optional tools swallow their own failures. A bad config means skip and carry on, never a blocked turn."}
```
Tag = real invariant id or short label; body = the rule + what happens on failure.

## Key idea callout

Weak: `"**Note:** this is very important."`

Better: `"**The key idea:** the assistant is not told what the files say. It sees itself reading them, with the real results, in the same conversation."`

One insight the whole design hangs on.

## Getting started

Weak:
````markdown
## Getting started
Run the tool and enjoy!
````

Better:
````markdown
## Getting started

```bash
pi
```

```text
/graft
goal: ... next: ... topics: 3 decisions: 2
```

`/graft` prints the ledger built so far: the notes the next fork compiles from.
````
Real command, real output, one sentence linking back to the terms above.
