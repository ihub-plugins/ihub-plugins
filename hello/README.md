# hello — the starter plugin

The smallest plugin that uses every mechanism this host offers, so you can read one directory and
know the whole contract. No network, no credentials, no third-party packages.

```bash
ihub plugin install ./hello        # or copy this directory into <config>/plugins/hello/
ihub hello greet 世界              # CLI face
ihub hello greet 世界 -j           # same body as GET /api/hello?name=世界
ihub plugin list                   # it is listed, enabled, removable
```

## What it demonstrates, file by file

| File | Teaches |
| --- | --- |
| `plugin.json` | the whole declaration: id, five faces, one wall cell, one config key |
| `plugin.py` | the code hooks — `handler` names in the manifest are functions here |
| `locales/en.json` · `locales/zh-CN.json` | copy lives in catalogs, the manifest only carries `@key` |
| `panel/index.html` | a self-contained screen; the host serves it on its own origin |

## The five faces, in one line each

```text
GET /api/hello?name=…     → route_greet()      HTTP
ihub hello greet <name>   → cli_greet()        CLI (--json == the HTTP body)
hello_greet               → mcp_greet()        MCP tool
presentation.tiles[0]     → fetch_cell()       one wall cell
panel/index.html                            own screen (iframe, isolated origin)
config.greeting                             settings.plugins.hello.greeting
```

The cell is a **producer**: the wall draws it once `hello.card` is in `wall.yaml` (drag it there in
the workbench, or add the id). Nothing else has to be running for it to answer.

`fetch_cell` returns the **fetch contract**: `{cell_id: {"ok": true, …}}` on success and
`{cell_id: {"ok": false, "error": {"message", "hint"}}}` on failure. The host turns a failure into a
`source_error` cell — never a fake green one. `ok()` / `err()` / `clip()` come from `ihub.plugin_api`,
so the summary cap and the envelope shape stay the host's decision, not the plugin's.

## Rules this sample follows (and a plugin must)

1. **Pure Python** — stdlib, host dependencies (`fastapi`, `requests`) and `ihub.plugin_api` only.
2. **Declaration in `plugin.json`, code hooks in `plugin.py`** — never a second copy of a field.
3. **No literals on screen** — text is a catalog key (`@name`, `@cli.help`); the value lives in `locales/`.
4. **Failures are user-facing** — `ToolError("what happened", hint="what to do")`, never a bare exception.
5. **An id is permanent** — `id` equals the directory name, `^[a-z0-9][a-z0-9-]{0,63}$`.

## Before you publish your own

```bash
python3 ../scripts/verify-registry.py          # index shape: ids, versions, pinned refs
python3 ../scripts/verify-host-load.py         # loads every plugin here into a throwaway host
```

Tag the version you want shipped (`<id>-v<version>` when the plugin lives in this repository) and add
exactly one entry to `../registry.json`.
