# ihub-plugins · Community Plugin Index

The official community plugin registry for **ihub** — a minimal, standalone GitHub repository inspired by Obsidian's `community-plugins` model.

ihub clients fetch `registry.json` directly to populate the plugin catalog (Settings → Plugin Management → Plugin catalog, or the `ihub plugin install <id>` CLI):

```
https://raw.githubusercontent.com/ihub-plugins/ihub-plugins/main/registry.json
```

## How it works

- `registry.json` is a single JSON document with one `plugins` array. Each entry records **only identity and bilingual descriptions**:
  - `id`: unique lowercase plugin slug (`^[a-z0-9][a-z0-9-]*$`, matches `manifest.json` `id`)
  - `name` / `name_zh`: English and Simplified Chinese display names
  - `author`: publisher or organization name
  - `description` / `description_zh`: English and Simplified Chinese short descriptions
  - `repo`: GitHub repository in `owner/repo` form
- Example entry:

  ```json
  {
    "id": "weather",
    "name": "Weather",
    "name_zh": "天气",
    "author": "ihub-plugins",
    "description": "Live weather, hourly & 7-day forecast, plus daylight & golden hour times",
    "description_zh": "实时天气、逐小时与七日预报，附日光与黄金时刻",
    "repo": "ihub-plugins/ihub-plugin-weather"
  }
  ```

## Version & trust policy (Obsidian-style)

- **No pinned `version`, `ref`, or `sha256` in the index.** Once a plugin is listed, new releases only need to be published on the plugin's own GitHub repository — no index PR is required for updates.
- At install time, ihub resolves the plugin repository's **GitHub Latest Release**, picks the prebuilt archive matching the client's `GOOS`/`GOARCH`, verifies SHA-256 against the release's `checksums.txt` when provided, and installs the extracted bundle into `~/.ihub/plugins/<id>/`.
- Users explicitly confirm plugin installation in ihub's confirmation dialog (the CLI/API likewise requires explicit management authentication and confirmation). Malicious or unmaintained listings can be removed from the index via a takedown PR.

## Requirements for listed plugins

1. Each plugin repository publishes GitHub Releases with prebuilt `.tar.gz` bundles:
   - Naming: `<id>-<os>-<arch>.tar.gz` (at least `darwin-arm64`, `darwin-amd64`, and `linux-amd64`).
   - Archive contents: `manifest.json` and the executable binary (`command[0]`) directly at the top level of the archive, plus any runtime assets such as `panel/` or `locales/`.
   - A `checksums.txt` file listing SHA-256 checksums is strongly recommended (ihub verifies it automatically).
2. Updates to listed plugins are installed from their Latest Release by default.

## Adding, editing, or removing entries

1. Add or edit your entry in `registry.json`, keeping the `plugins` array sorted alphabetically by `id` (do **not** add `version`, `ref`, or `sha256` fields).
2. Run the stdlib-only Go validator locally (Go 1.21+):

   ```bash
   go run verify.go
   ```

3. Open a pull request. The `Validate registry` GitHub Action runs the same check on every PR.

## For users: installing a listed plugin

```bash
# By registry short name (resolves repo from this index, downloads Latest Release bundle)
ihub plugin install weather

# Reinstall / update an already installed plugin from its Latest Release
ihub plugin install weather --force --mode release
```

You can also browse and one-click install everything from **ihub Settings → Plugin Management → Plugin catalog**.

---

## 中文说明（简要）

本仓库是 ihub 的社区插件索引，参考 Obsidian `community-plugins` 的极简模式：`registry.json` 只登记插件身份与中英文介绍（`id`、`name`、`name_zh`、`author`、`description`、`description_zh`、`repo`），**不锁版本号与哈希**。插件发新版只需在各自仓库发布 GitHub Latest Release，客户端安装时自动拉取最新预编译包（有 `checksums.txt` 时自动校验 SHA-256）。收录或下架条目请修改 `registry.json`（按 `id` 字母序排列）并运行 `go run verify.go` 后提 PR。
