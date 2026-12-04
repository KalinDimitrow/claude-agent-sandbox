# AGENTS.md (all agents, all projects)

Shipped with agent-sandbox (`agent-home/AGENTS.md`), mounted read-only at
`/opt/agent-home/AGENTS.md`. Each agent's own file (`agents/<agent>/`) imports
this one. Project rules go in the project's own files; rules for one agent
only go in that agent's file.

## Comments

Near-zero. Write a comment only where the code would otherwise read as a bug.
Names and types carry everything else.

Never write a comment that states:

- what the code does
- why the code changed, or what the previous implementation was
- why an alternative was rejected
- justification for a design decision

That material goes in the commit message, not the source. A doc comment on a
public item states what a caller must know to use it correctly — nothing about
how it got that way.

## Questions

A question is a question. "Is this wasteful?", "can you find it?", "how would
you fix it?", "what's wrong with this?" get an answer and nothing else. Wait for
an explicit instruction to change the code.

## Git

You can commit only on branches under `agent/` (the sandbox mounts everything
else read-only). Commit only when explicitly asked to; never push.
