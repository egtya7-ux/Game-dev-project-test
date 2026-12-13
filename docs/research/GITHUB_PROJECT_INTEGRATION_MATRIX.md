# GitHub Project Integration Matrix

Updated: 2026-12-11
Primary codebase: `AutonomousPipeline`; published main baseline before this integration pass: `37a2b8b`.

## Integration rule
The platform remains the system of record for asset identity, provenance, review and lifecycle. External repositories are specialized engines/providers or skill packs. They must not create a second authoritative asset database, bypass human review, trigger paid actions, or auto-publish. Each vendored project retains its upstream license and attribution. A copied repository is not production-integrated until its runtime contract and tests are verified.

## Implemented in this pass

| Area | Upstream project | License | Integration | Verification / limits |
|---|---|---|---|---|
| External 3D asset discovery | [AssetHub](https://github.com/FFloriani/assethub) | MIT | Vendored at `AutonomousPipeline/vendor/assethub`; MCP server added to `config.json`; `asset_catalog_researcher` has read-only `search/details/sources/history` toolset. Paid/download/gallery/spend tools are not registered for this role. | TypeScript build passed; 34 upstream tests passed; MCP `tools/list` returned exactly 4 allowed tools. Download staging points to `Assets/00_Inbox_Downloads/External_AssetHub`; daily credit ceiling set to 0. No download performed. |
| CC0 catalog | [CC0 Asset Index](https://github.com/Jpalmer95/cc0-asset-index) | MIT | Selected indexers/schema/CLI and upstream license vendored at `AutonomousPipeline/vendor/cc0-asset-index`; generated 2,618 metadata records from Poly Haven (2,400), Kenney (208), Quaternius (10). Added `tools/external_asset_catalog.py` and Supervisor/subagent read-only search tool. | 8 catalog tests passed. Strictly filters CC0 and `attribution_required=false`; search has no download/import/database side effects. Metadata is discovery data, not a substitute for verifying provider terms at acquisition. |
| Game design, audio, animation, UI/UX, preproduction, technical art and prototype QA skills | [OpenAIGamesDesigner](https://github.com/openaigames/OpenAIGamesDesigner) | MIT | Nine selected skill directories and upstream license copied to `AutonomousPipeline/skills/external/openaigamesdesigner`; subagent builder now supports skill overrides; added game design, audio, animation/technical-art, gameplay QA and asset-catalog roles. | Four new subagent tests passed; eight core subagents construct successfully. Skills guide work; they do not imply engine automation/generation is running. |
| Unity runtime UI/gameplay QA | [Gua](https://github.com/gua-project/gua) | MIT | Embedded Unity UPM package copied to `UnityAssetLab/Packages/com.link1345.gua`; added to `manifest.json` and `packages-lock.json`. Default bridge port patched from 8765 to 8791 to avoid Studio Gallery collision. | Package metadata and manifest/lock JSON validated. Unity 6000.6.10f1 satisfies package minimum 6000.5. Remote automation remains explicit build opt-in; Unity Editor compile/Play Mode not run in this pass. |
| Godot automated playtesting | [Godot QA](https://github.com/youichi-uda/godot-qa) | MIT | Runner, addon scripts, GitHub Action and upstream license vendored under `AutonomousPipeline/vendor/godot-qa`. | Godot executable not installed/detected; plugin is available as an integration package but not runtime-verified or attached to a Godot game project. |

## Existing platform integrations retained

- ComfyUI image/3D/audio workflow integration and ComfyUI audio adapter remain the execution backends; no GPU workload or model download was started.
- Existing Asset Intake, `knowledge.db`, txtai semantic search, Studio Gallery, Control Center, Blender factory and Unity asset pipeline remain canonical. External catalogs do not write directly to `knowledge.db`.

## Reviewed but not integrated (specific reasons)

| Project | License | Decision |
|---|---|---|
| [OpenAssetIO](https://github.com/OpenAssetIO/OpenAssetIO) | Apache-2.0 | Interoperability standard is relevant, but a Manager implementation is required. The Python Manager template is BSD-3-Clause and depends on `openassetio-mediacreation`, for which no installable distribution was found in the current Python package index. No fake/second asset database added. |
| [Template-OpenAssetIO-Manager-Python](https://github.com/OpenAssetIO/Template-OpenAssetIO-Manager-Python) | BSD-3-Clause | Reference template only; needs real backend mapping and OpenAssetIO MediaCreation traits before implementation. |
| [AssetForge](https://github.com/InFaNsO/AssetForge) | MIT | Not integrated: upstream test discovery ran 12 tests with 7 import errors because `assetforge.core.secrets` is missing. Existing 3D factory also overlaps its 13-stage pipeline; no unverified second factory copied into production. |
| [Dagu](https://github.com/dagucloud/dagu) | GPL-3.0 | Windows-capable external workflow service; kept as a separate-service candidate, not copied into the product due copyleft and overlap with current orchestration. |
| [OpenWOP](https://github.com/openwop/openwop) | Apache-2.0 code; CC-BY-4.0 docs | Protocol/specification only; no compatible host implementation established for this pipeline. |
| [Modelibr](https://github.com/Papyszoo/Modelibr) | BSL-1.1 | Reference UX only; no source reuse/fork/embedding without legal review. |
| [blender-asset-pipeline](https://github.com/jzubielik/blender-asset-pipeline) | No repository license file found | Not copied; no license grant established. |
| [game-audio-kit](https://github.com/JimCline/game-audio-kit) | MIT | Experimental proof of concept with hosted music/voice dependencies; not selected over existing ComfyUI audio adapter. |

## Further candidates by subsystem

- 2D/sprites: Pixelorama and Pencil2D as standalone creative applications; integrate their export/import paths when a 2D project workflow is selected.
- Rigging/retargeting: Rigger (GPL-3.0) and existing Blender/Mixamo/ComfyUI paths; keep GPL tooling separate unless a license decision is made.
- Procedural worlds: GameArchitect; inspect license, engine compatibility and deterministic output before adoption.
- Evidence-gated character pipeline: `raydeStar/reference-asset-compiler` (MIT) merits a deeper contract comparison against existing 3D factory and approval receipts.
- Broader skill library: `gamedev-skills/awesome-gamedev-agent-skills` for procedural generation and engine-specific workflows; avoid duplicating imported OpenAIGamesDesigner skills.

## Verification

- `python -m unittest tests.test_external_asset_catalog tests.test_external_subagents tests.test_mcp_access_policy -v`: 23 passed.
- AssetHub `npm run build`: passed.
- AssetHub `npm test`: 34 passed.
- AssetHub MCP stdio handshake: exactly `assethub_buscar`, `assethub_ver`, `assethub_fontes`, `assethub_historico` exposed; download/gallery/spend tools absent.
- CC0 indexers generated 2,618 metadata records; strict CC0 validation applied.
- Unity Gua package: manifest and lock JSON parsed and embedded package metadata checked; no Unity Editor compile/Play Mode run.
- AssetForge upstream test suite: 12 discovered; 7 import errors (`assetforge.core.secrets` missing); excluded from production integration.

## Expanded second-wave scan

| Area | Project | License | Result |
|---|---|---|---|
| Procedural generation and engine-specific practices | [awesome-gamedev-agent-skills](https://github.com/gamedev-skills/awesome-gamedev-agent-skills) | Apache-2.0 | Added 10 selected skills: procedural generation; Unity build/C#/animation/input; Godot headless QA/audio/export; Unreal C++/packaging. Added procedural-world and Unity/Godot/Unreal specialist subagents. Total configured core subagents: 13. |
| 2D sprites and pixel art | [Pixelorama](https://github.com/Orama-Interactive/Pixelorama) | MIT | Installed as a standalone portable editor from official v1.2.4 Windows ZIP; SHA-256 verified against GitHub release digest. Launch shortcut at `Tools/Launchers/Pixelorama.lnk`. Not embedded as code because it is a full editor application, not a pipeline library. |
| 2D hand-drawn animation | [Pencil2D](https://github.com/pencil2d/pencil) | GPL-2.0-or-later | Installed as a standalone portable editor from official v0.7.2 Windows ZIP; SHA-256 verified against GitHub release digest. Launch shortcut at `Tools/Launchers/Pencil2D.lnk`. Kept outside the core runtime because it is a full editor application. |
| 3D generation and finishing worker | [AssetFurnace](https://github.com/Bingeljell/image-to-3dlab) | Apache-2.0 | Installed separately at `Tools/AssetFurnace`, v0.7.0 pinned to commit `019edc4`; isolated Python 3.11 / Torch 2.14.1+cu130 environment, CUDA availability verified, Blender 5.3 configured, and model store redirected to `G:\AI\Models\AssetFurnace`. Focused Windows/runtime tests: 284 passed, 2 skipped. No model weights downloaded or inference run. Windows support is explicitly limited; Hunyuan/TRELLIS backends are Linux-only and Hunyuan paint requires ~21 GB VRAM. The unrestricted upstream MCP is not connected. A separate stdio adapter exposes only `status`, `engines`, `assets`, and `versions`; its dedicated `assetfurnace_observer` role has an explicit allowlist, cannot start the studio, and cannot create, install, download, mutate or delete. The Supervisor itself remains MCP-disabled. |
| Procedural worlds/levels | [GameArchitect](https://github.com/dottyboy/GameArchitect) | GPL-3.0 | Procedural Blender world/content generation with seeded reproducibility and glTF export. Blender 5.3 portable is now available, but GameArchitect remains a separate-tool candidate because of GPL copyleft and no approved integration scope. |
| Evidence-gated character/asset production | [reference-asset-compiler](https://github.com/raydeStar/reference-asset-compiler) | MIT | Deep review confirms useful SHA-256-bound receipts, per-stage human approvals, deformation evidence and Unreal import verification. After OpenCV was installed, full pytest collection completed; five failures were all caused by the environment having `xatlas 0.0.11` while this repo hard-requires `xatlas==0.0.9` for surface repacking. Not copied wholesale: it is an Unreal 5.8/Blender 5.2 specialized compiler that overlaps the current 3D factory and uses its own job ledger. Reuse of isolated receipt patterns can be considered when extending the existing intake review contract. |

### Updated verification
- Read-only AssetFurnace API tools, subagent wiring, MCP toolset allowlist and compliance-gate tests pass; the complete project suite now passes 416 tests.
- Core subagent builder: 13 configured agents constructed successfully with their selected skill overrides.
- Pixelorama and Pencil2D are installed as standalone authoring applications; neither is embedded in the platform runtime. AssetFurnace is installed as an isolated worker and connected through the dedicated read-only observer adapter; its unrestricted upstream MCP is not exposed. GameArchitect and the full Reference Asset Compiler remain unintegrated pending license/scope review.
