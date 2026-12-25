# Anchorty: more utility

Status: the owner asked to take features and utility as far as possible and left the choice open. Date: 2026-12-24.

**Aim:** an agent that gets better after it is shared, not only before. Everything here feeds the loop: people ask, gaps show, the owner
fixes, Anchorty retests.

| Feature | What it does | Rules that matter |
|---|---|---|
| Knowledge gaps | Groups what visitors asked and the agent declined or got a thumbs-down for | The owner sees questions, never whole conversations; visitors are told |
| Ask a human | A visitor leaves a way to reach them and a note | Only if the owner switched it on; deleted after 90 days |
| Suggested questions | Up to four, chosen by the owner, shown to visitors | Test questions stay private unless chosen |
| Web pages as files | One page per address, checked daily if wanted | Never reaches private networks; no crawling |
| Automatic retest | When a watched page changes | A version that turned out worse is kept but not published |
| Scans and photos | Read with a local model | Limits on pages; the text is marked as read from an image |
| Model trials | The agent's own test set, answered by another model of the same provider | Same tests, same judge; switching needs a retest |
| MCP | Claude and other AI apps can ask the agent | Same keys and limits as the API |
| CI | Tests on every push | |

**Left out:** crawling whole sites, sending email, agents that act in other systems.
