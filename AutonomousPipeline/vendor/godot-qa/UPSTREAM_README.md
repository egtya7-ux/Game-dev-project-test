# Godot QA — Automated Playtest Runner for Godot 4

Run scripted playtests of your Godot game in CI. On every push, a headless Godot
launches your scenes, replays inputs, asserts node state and on-screen text,
diffs screenshots against baselines, and fails the build when something breaks.

- **No editor, no plugin activation** — a single `SceneTree` script, pure GDScript, zero dependencies
- **Logic mode** runs fully headless (no GPU) on any runner
- **Visual mode** renders for real (xvfb + software GL on Linux CI) and pixel-diffs screenshots against committed baselines
- **JUnit XML** output — failures show up directly in the GitHub test UI
- Exit code `0`/`1`, so it just works as a CI gate

```yaml
# .github/workflows/qa.yml
jobs:
  qa:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: youichi-uda/godot-qa@v1
        with:
          project-path: .
          scenario: res://tests/qa/smoke.json
          junit: qa-report.xml
```

That's genuinely the whole setup: if your project doesn't bundle
`addons/godot_qa/`, the action injects it automatically at runtime.

## Scenario format

A scenario is a JSON file: a scene to load and a list of steps.

```jsonc
{
  "scene_path": "main",              // "main" = project main scene, or "res://scenes/level1.tscn"
  "steps": [
    {"type": "input",  "action": "ui_accept", "pressed": true, "auto_release": true},
    {"type": "input",  "keycode": "KEY_SPACE", "pressed": true},
    {"type": "wait",   "seconds": 0.5},
    {"type": "wait",   "node_path": "/root/Main/Player", "timeout": 5.0},
    {"type": "assert", "node_path": "/root/Main/Player", "property": "health",
                       "expected": 100, "operator": "eq"},
    {"type": "assert", "text": "Game Over", "partial": true},
    {"type": "screenshot", "name": "title", "max_diff_percentage": 1.0}
  ]
}
```

- **input** — keys, mouse clicks/moves, input actions, timed sequences
- **wait** — fixed seconds, or until a node appears (with timeout)
- **assert** — node property with operators `eq neq gt lt gte lte contains type_is`
  (indexed properties like `position:x` supported), or on-screen text search
- **screenshot** — saves `<name>.png`; if a baseline with the same name exists,
  pixel-diffs against it and fails when the diff exceeds `max_diff_percentage`

### Writing scenarios with AI

The scenario format is identical to the `run_test_scenario` format used by
[**Godot MCP Pro**](https://godot-mcp.abyo.net/), our 169-tool MCP server that
connects Claude Code / Cursor to the Godot editor. The loop this enables:

1. Ask your AI assistant to build a feature — and to write a QA scenario for it
2. The AI runs the scenario live via MCP while developing
3. Commit the same JSON file — Godot QA replays it on every push, forever

Godot QA is free and fully standalone; no MCP required.

## Running locally

```bash
# one-time resource import
godot --headless --path . --import

godot --headless --path . -s res://addons/godot_qa/runner.gd -- \
  --scenario res://tests/qa/smoke.json \
  --report qa-report.json \
  --junit qa-report.xml
```

Copy `addons/godot_qa/` into your project (no plugin activation needed).
For screenshot steps, drop `--headless` (a real rendering context is required;
under `--headless` a screenshot step is an explicit error, never a silent blank image).

- CLI flags: `--scenario` (required), `--report`, `--junit`, `--screenshots-dir`, `--baseline-dir`
- Paths accept `res://`, `user://`, or absolute OS paths
- Exit codes: `0` all passed · `1` failures or errors · `2` bad arguments/scenario

## GitHub Action inputs

| input | default | notes |
|---|---|---|
| `project-path` | — | directory containing `project.godot` |
| `scenario` | — | scenario JSON |
| `godot-version` | `4.6.1` | downloaded and cached automatically |
| `report` | `qa-report.json` | JSON report path |
| `junit` | — | JUnit XML path (optional) |
| `screenshots-dir` / `baseline-dir` | — | visual mode directories |
| `visual` | `false` | `true` = real rendering via xvfb + Mesa (`gl_compatibility`), Forward+ projects are switched to software GL automatically |

### Visual baselines

Use images captured **in CI** as baselines, not local ones (fonts and drivers differ).
Bootstrap: run once with `screenshots-dir` and no baseline → download the artifact →
commit the PNGs to your baseline dir. CI-to-CI rendering is byte-stable (we observe
0.0% diff), so tight thresholds are practical. This repo's
[`qa.yml`](.github/workflows/qa.yml) is a working example, including a
deliberate-failure test.

## Requirements

- Godot 4.4+ (tested on 4.6.1)
- CI: GitHub Actions ubuntu runners out of the box; any CI works via the CLI
- Local: Windows / macOS / Linux

## 日本語

pushするたびにヘッドレスGodotがゲームを起動し、入力を再生してノード状態・画面テキスト・
スクリーンショット差分を検証するCIテストランナーです。シナリオJSON形式は
[Godot MCP Pro](https://godot-mcp.abyo.net/ja/) の `run_test_scenario` と互換で、
開発中にAIへ書かせたテストシナリオを、そのままCIの回帰テストとして使い回せます
（本ツール単体でも動作します。MCP不要・無料・MIT）。

GitHub Actions では上記の `uses: youichi-uda/godot-qa@v1` だけで動きます
（プロジェクトにaddonが無ければactionが自動注入。ローカル実行時のみ
`addons/godot_qa/` のコピーが必要、プラグイン有効化は不要）。

## Development

Root `addons/godot_qa/` is the source of truth; `fixture/` is the self-test Godot
project (run `sync-fixture.ps1` / `sync-fixture.sh` after editing the addon).
Sample scenarios live in `tests/qa/` (`smoke.json`, `failing.json`) and
`fixture/tests/qa/` (`visual.json` + CI baselines).

## License

[MIT](LICENSE) — by [Youichi Uda](https://y1uda.itch.io/), author of
[Godot MCP Pro](https://godot-mcp.abyo.net/), [Aseprite MCP Pro](https://y1uda.itch.io/aseprite-mcp-pro), and other AI-powered gamedev tools.
