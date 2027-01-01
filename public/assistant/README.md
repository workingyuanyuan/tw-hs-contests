# 找比賽：條件搜尋和助理

`/assistant/` is one static page over the catalogue's own data files. The form and the assistant call the same functions (`contest-tools.js`, `app.js`). The assistant runs in the visitor's browser; the visitor chooses the AI provider and pays with their own key, which stays in that browser and goes only to that provider.

| File | Role |
| --- | --- |
| `contest-tools.js`, `contest-data.js` | The look-ups, and the one place that fetches `../index.json` and `../data/contests.json` |
| `read-actions.js`, `site-actions.js` | The assistant's four tools: two look-ups, and two visible changes on this page (the list, the notice to copy). Nothing is sent or registered |
| `bridge/bridge-actions.js` | The two look-ups, open to assistants of other sites |
| `taiwan_contest_finder.hocon`, `agent-manifest.json` | The assistant's instructions and the manifest: edit these, then build |
| `taiwan_contest_finder.network.json`, `agent-mcp.json`, `.well-known/`, the other files in `bridge/` | Written by the build; not edited |
| `runtime/` | Copied unchanged from the skill; Apache License 2.0 (`runtime/LICENSE.txt`) |

`site.js`, `assistant.css` and the stand-ins in `/tests/assistant/` come from the same skill, `agentify-website` in <https://github.com/cognizant-ai-labs/agentic-web> (Apache License 2.0), and are changed for this site.

```
node <skill>/scripts/build_network.mjs taiwan_contest_finder.hocon --manifest agent-manifest.json
node --test "tests/assistant/*.test.mjs"     # from the repository root
node <agentic-web>/conformance/check_site.mjs https://yuanaruru.com/tw-hs-contests/assistant/
```
