# ihub Plugins

Third-party plugins for [ihub](https://github.com/inkandcoin/ihub): the tools that ship on their own
release cycle instead of inside the host.

This repository hosts **the samples plus a small index**: three plugins you can read end to end, and a
`registry.json` that lists exactly those. Everything with its own release cycle lives in its own
repository and is installed by repository spec — not from this index.

### Hosted here (samples, one directory each)

| Plugin | What it does |
| --- | --- |
| [`hello`](hello/) | **The starter sample**: one route, one CLI command, one MCP tool, one wall cell and one config key — read this one first |
| [`zdic`](zdic/) | Chinese characters and words: pinyin, radicals, stroke counts, definitions (the smallest *real* plugin) |
| [`weather`](weather/) | Current conditions and a 7-day forecast per location, one wall card each (the wall-cell sample) |

### Not in this index (own repositories)

`agent-office`, `dev-topology`, `event-bus`, `markets`, `memos`, `net-atlas`, `rclone`, `repo-orbit` and
`token-ledger` live in their own repositories and are **not** listed in `registry.json` here. Install
them straight from the repository:

```bash
ihub plugin install ihub-plugins/ihub-plugin-memos            # owner/repo
ihub plugin install ihub-plugins/ihub-plugin-rclone@v0.1.0    # pinned ref, for reproducibility
```

`registry.json` carries exactly the samples this repository hosts, so `ihub plugin search` shows what
is maintained here and nothing it cannot vouch for.

Each directory is one plugin (`plugin.json` + `plugin.py` + `locales/` + optional `panel/`), and
`registry.json` is the static index consumed by `ihub plugin search/install`. Every plugin here
currently declares `version: 0.1.0` and `min_ihub: 0.1.0` and is tagged `<id>-v0.1.0`.

**Read `hello/` first.** It is the smallest plugin that touches every mechanism (five faces, a
wall cell with the fetch contract, a config key, a self-contained panel), it needs no network and
no credentials, and its `README.md` maps each file to the rule it demonstrates.

This registry is ihub's **default** plugin index (`DEFAULT_REGISTRY_URL` in the host's
`settings.py`), so no configuration is needed:

```bash
ihub plugin search zdic            # lists what this index offers
ihub plugin install zdic           # by id: resolves through the index
ihub plugin install zdic --force   # reinstall/upgrade over an existing copy
```

An install by id is reproducible: every entry pins a `ref` (a tag), so `ihub plugin install zdic`
fetches exactly the version the index names, not whatever `main` is today. Plugins in this
repository are tagged `<plugin-id>-v<version>` (`zdic-v0.1.0`), because one
repository carries two independent release lines.

Installing straight from the checkout also works — the installer takes a subdirectory:

```bash
ihub plugin install ihub-plugins/ihub-plugins#zdic              # from GitHub, by subdirectory
ihub plugin install ~/Projects/ihub-plugins/zdic --id zdic   # from a local checkout
```

An install **by id** from an entry that carries `subdir` needs a host that merges the index entry's
`subdir` into the GitHub install path. Hosts that predate that behaviour unpacked the repository root
and refused the wrong plugin — on those, name the subdirectory explicitly as above.

## Adding a third-party plugin

Plugins from other people are **not** copied into this repository, and the index no longer lists them
either: they keep their own repository, their own tags and their own install spec
(`ihub plugin install owner/repo[@ref]`). That keeps `ihub plugin search` honest — it only shows what
this repository maintains and can vouch for.

The index is still what `ihub plugin install <id>` resolves for the plugins hosted here, and the flow
for adding one (declaration, code hooks, locales, tagged release) is unchanged — see `CONTRIBUTING.md`.

The entry must carry `name_zh`/`description_zh` (the index is fetched before any plugin exists, so the
Chinese UI can only read them), a real tag, and a `min_ihub` that matches what the plugin actually needs.
`python3 scripts/verify-registry.py --network` is the gate: it fetches the plugin's `plugin.json` at the
pinned tag and fails when `version` / `min_ihub` / `id` disagree.

Step-by-step, review criteria and the alternative (hosting the code here) live in
[CONTRIBUTING.md](CONTRIBUTING.md).

## Releasing a plugin

Bump the plugin's `plugin.json`, update its `registry.json` entry (`version`, `min_ihub`, `ref` — all
three must match), tag `<plugin-id>-v<version>`, then push the tag. The check below is what enforces
the first two locally:

```bash
python3 scripts/verify-registry.py            # shape + drift against hello/, zdic/ and weather/
```

Plugins run as arbitrary Python code inside the host process. Install only plugins you trust. See
[docs/plugins.md](https://github.com/inkandcoin/ihub/blob/main/docs/plugins.md).

## Layout

```text
<plugin-id>/
  plugin.json
  plugin.py
  <plugin-id>_impl.py   # vendored logic: a plugin cannot import host internals
  locales/              # en.json + zh-CN.json — the plugin's own strings
  panel/index.html      # optional tool page, served by the host at /api/plugins/<id>/panel
scripts/                # verification (see below)
registry.json
```

Plugin releases are tagged as `<plugin-id>-v<version>`; `registry.json` is the source of truth for
the catalog.

## Check before pushing

```bash
python3 scripts/verify-i18n.py        # locale parity, @keys, t("…") call sites, leftover Chinese, registry
python3 scripts/verify-registry.py    # entry shape + drift against each plugin.json
python3 scripts/verify-registry.py --network   # external entries: their plugin.json at the pinned tag
python3 scripts/verify-host-load.py   # load every plugin into a real host, in both languages
```

`verify-host-load.py` needs `ihub` on PATH (`uv tool install "inkandcoin-ihub>=0.1.0"`) and runs in a throwaway
config root, so it never touches `~/.ihub`. CI runs all three.

## Panels

Both plugins ship a **single self-contained HTML file** under `panel/index.html`, declared as
`"presentation": {"panel": "panel/index.html"}`. The host serves it at `GET /api/plugins/<id>/panel`
and the workbench shows it in an iframe, so the only contract is the HTTP API — nothing imports the
host's React tree. Details: [docs/panels.md](docs/panels.md).

## Translating a plugin

Plugins own their strings; the host catalog only knows the core's. Each plugin ships
`locales/en.json` and `locales/zh-CN.json` (flat `{"key": "text"}`, `{param}` placeholders filled by
the host), declares `"name": "@name"` and friends in `plugin.json`, and calls
`translator("<plugin-id>")` from `plugin.py`:

```python
from ihub.plugin_api import translator
t = translator("memos")
raise ToolError(t("err.hint.network"))
```

`keywords` stay bilingual on purpose (search terms, not display text), `name`/`description` in the
manifest are `@keys`, and log lines stay untranslated because they are developer-facing.
`registry.json` entries carry English `name`/`description` plus `name_zh`/`description_zh`, since
registry metadata is fetched before anything is installed.

Host-side mechanics: [docs/plugins.md §9](https://github.com/inkandcoin/ihub/blob/main/docs/plugins.md).
