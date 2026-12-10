# Production Tracking & Publishing OSS Research
**Prepared:** 2026-12-10  
**Research location:** `G:\Games-dev\_parallel_research`  
**Constraint:** no inspection of the in-progress work in `AutonomousPipeline`; no edits to that repository.

## 1. Executive conclusion

For this platform, the most useful pattern to adopt next is a **plugin-based publish/QA gate**, not a second project-management platform.

The evaluation produced these decisions:

1. **Pyblish — best focused candidate for an isolated publish-stage prototype.** Its collector → validator → extractor → integrator model maps naturally to game-asset intake, validation, staging/export and explicit promotion. It imported and passed a four-stage smoke test on the machine's Python 3.11 without installing packages. License is LGPL-3.0, so it is not a permissive MIT/Apache dependency.
2. **AYON — strongest large studio-pipeline architecture reference, but not a near-term dependency.** Its open `ayon-core` is Apache-2.0, but it is an addon foundation in a much larger ecosystem, not a small embeddable SDK. Its Workflow addon is documented as a premium AYON Studio feature; the workflow addon docs also flag early development/backwards-compatibility risk.
3. **Prism Pipeline 2 — useful standalone workflow reference and optional DCC companion, not a core replacement.** Free core is LGPL-3.0 and includes useful asset/shot management, scene versioning, folder templates and multiple DCC plugins. Many features that would overlap with a unified platform—asset libraries, user roles, project management and several engine/plugin integrations—are Plus/Pro.
4. **Kitsu — optional external production tracker for a future multi-person studio workflow.** It supplies task assignment, review/version collaboration and APIs, but the application/API are AGPL-3.0 and self-hosting requires a service stack (Python, Node, PostgreSQL, Redis and web server). It should be a connector, not merged into our core.

No one of these products should become another source of truth for our central asset database. The existing asset identity and metadata layer remains authoritative.

## 2. Pyblish: focused publishing engine

Repository: https://github.com/pyblish/pyblish-base  
License file: LGPL-3.0  
Inspected commit: `f6c1db62afac92a1cb3a526efb831b62e3832d06`  
Commit date: 2026-06-17  
Working copy: `vendor\pyblish-base`  
Snapshot: 102 tracked files; eight main test modules plus compatibility test groups.

### 2.1 What it supplies

The core has explicit plugin roles:
- **Collector:** discovers and creates publish instances / asset records from the current context.
- **Validator:** checks an asset or instance before it may advance.
- **Extractor:** creates concrete output files/resources from the working context.
- **Integrator:** registers or promotes the extracted output into the target pipeline.

It also provides plugin discovery, host/target/family filtering, ordering, progress/result information, optional interactive actions and a default mechanism that halts later publish steps when validation fails.

This is a notably good fit for a controlled publishing boundary:
- inspect a staged asset;
- collect metadata and expected files;
- validate file type, dimensions, mesh constraints, UVs, texture sets, naming, size and provenance;
- extract/package into a versioned staging location;
- integrate only after the platform's approval decision.

### 2.2 What it does not supply

Pyblish is **not** a durable job scheduler or asset database. It does not replace:
- central asset identity and metadata;
- long-running job persistence and restart recovery;
- worker/GPU scheduling;
- queues, resource locking or distributed execution;
- canonical storage/version history;
- user permissions and platform UI.

It should be used at a clear publish/QA boundary, called by our existing or future worker system. Never put a 30-minute AI generation inside a synchronous publish plugin if that generation belongs in a durable job runner.

### 2.3 Local validation performed

A shallow clone was created under `vendor\pyblish-base`. No package was installed.

Checks:
- `python -m compileall -q ...\pyblish` — passed.
- Imported `pyblish.api` and `pyblish.util` directly from the isolated checkout using Python 3.11.
- Executed a smoke pipeline with four plugins: Gather (Collector), Check (Validator), Export (Extractor), Register (Integrator).
- Verified that the validator ran before extraction, and that integration ran only after successful extraction.
- Result: four plugin result records; all smoke assertions passed.

This is a focused integration smoke test only. It is **not** a run of Pyblish's entire upstream test suite. No dependencies were installed.

### 2.4 License and compatibility notes

The repository's `LICENSE.txt` and `setup.py` identify LGPL v3. GitHub's repository metadata does not classify the license cleanly, so use the actual license file and package metadata, not an API badge, as the source to review.

The library has a long backwards-compatibility history, including Python 2 support in its metadata. It successfully imported and ran this focused test on Python 3.11. The packaging script imports the deprecated `imp` module, so packaging/build modernization and exact target-interpreter support should be checked before making it a normal dependency.

**Decision:** short-list it for a sandbox publish-gate prototype after the other coding agent's work is finished and we can choose an implementation area that does not overlap. Before redistributing or linking it in a shipped application, satisfy LGPL obligations and obtain the appropriate legal review.

## 3. AYON: large-pipeline architecture reference

Main code checked:
- https://github.com/ynput/ayon-core
- https://github.com/ynput/ayon-launcher
- Official docs: https://docs.ayon.dev/

### 3.1 Verified structure and license

The public `ayon-core` repository reports Apache-2.0. Its README describes the core as the addon foundation: initialization/discovery of addons, shared publishing plugins, base classes for integrations, global hooks, loaders, launcher actions, pipeline API and artist GUI tools.

It is not by itself the complete AYON product. AYON is organized around a broader ecosystem of server, launcher, core and specialist addons; the modular addon approach is a useful architecture reference.

The inspected `ayon-core` development `pyproject.toml` specifies Python `>=3.11,<3.12` and a sizable dependency set including Qt/PySide6, Pyblish, OpenTimelineIO, NumPy and other tooling. GitHub reported the repository pushed on 2026-12-10. This is a substantial environment and integration commitment, not a light plugin drop-in.

### 3.2 Publishing ideas worth adopting

AYON's publishing documentation describes a two-part create/publish workflow and four important responsibilities:
1. Collect relevant data from the publish instances.
2. Validate the content and block invalid publishes.
3. Extract to a staging directory.
4. Integrate into the official publish directory and register the published product.

The most important asset policy is that published versions should be versioned and immutable: a correction creates a new version instead of modifying the prior published result. This aligns with the safe staging → approval → promote boundary in our integration blueprint.

### 3.3 Workflow addon caution

AYON's Workflow addon introduces a browser-based node graph for chaining tasks across DCCs and farm jobs, with retry/revert and resumable execution concepts. However:
- its official documentation marks it as initially developing / potentially backwards-incompatible;
- AYON's product documentation identifies it as a premium AYON Studio feature.

**Decision:** use AYON's publishing conventions and addon/plugin architecture as design references. Do not adopt the full AYON stack or depend on its premium Workflow addon as a foundation for this project.

## 4. Prism Pipeline 2: useful companion, limited free/open-source fit

Sources:
- Repository: https://github.com/PrismPipeline/Prism
- Plans/features: https://prism-pipeline.com/plans/
- Licensing: https://prism-pipeline.com/docs/latest/general/licensing/
- Changelog: https://prism-pipeline.com/docs/latest/changelog/

### 4.1 Free plan capability

The Free plan is LGPL-3.0 and may be used in commercial and non-commercial projects. The published feature table includes:
- asset/shot management;
- scene-file versioning and older-version access;
- customizable folder structure and naming templates;
- Blender and multiple DCC plugins;
- ComfyUI plugin (added to the Free plan in Prism 2.1.4 changelog);
- community support.

The Blender integration supports versioning workfiles, opening a Project Browser, import/export states and playblast/render versioning. This shows a mature DCC companion model, but does not make Prism a library we need to embed into our core.

### 4.2 Paid feature boundary

The current published plan matrix places several higher-level features in Plus or Pro, including:
- asset libraries;
- user roles and permissions;
- Kitsu/FTrack/ShotGrid/project-management integrations;
- Unreal Engine and USD integrations;
- Substance Painter, ZBrush and other plugins;
- Execution Graph (Pro).

Avoid basing the platform's core roadmap on paid-only features when evaluating the open-source component.

### 4.3 Decision

Prism Free is worth knowing as an optional DCC companion and as a reference for scene-versioning/import/export UX. However, it overlaps with a platform that already has its own asset library, services, Control Center and ComfyUI integrations. Installing it as a parallel system may create another project structure and another source of asset/version metadata.

**Do not install it as part of this research task.** Revisit a Prism connector only if a real Blender user workflow is still missing after the current platform audit.

## 5. Kitsu: external collaboration / production-tracking option

Sources:
- Application repository: https://github.com/cgwire/kitsu
- Developer docs: https://dev.kitsu.cloud/
- Self-hosting: https://kitsu.cloud/self-hosted/

### 5.1 Capabilities

Kitsu is a collaboration and production-tracking platform for animation, VFX and game studios. Its API and ecosystem cover:
- productions, assets, shots and tasks;
- versions, files, previews and validations;
- comments/reviews and task progress;
- event notifications;
- REST API (Zou), Python SDK (Gazu), JavaScript SDK and CLI;
- custom actions and plugins.

This could be valuable if the platform grows into a multi-user studio where artists need assigned tasks, review rounds, client feedback and cross-department delivery tracking.

### 5.2 Costs and risks

The Kitsu application and API (Zou) are AGPL-3.0. It is self-hostable, but requires operational infrastructure including Python, Node, PostgreSQL, Redis and a web server, plus backup, monitoring and upgrade responsibilities.

It also has its own production/task/asset model. Mirroring that model inside our platform without a clear boundary would create duplicate records and synchronization conflicts.

### 5.3 Decision

Do not embed Kitsu code or introduce its database into the core. Keep it as a possible external tracker behind a connector:
- our asset ID maps to the corresponding Kitsu entity ID;
- our platform remains authoritative for technical asset files and generated artifacts;
- Kitsu can optionally own people, task assignment, approvals and production status if collaboration requirements justify it;
- sync via API/events, with an explicit source-of-truth policy per field.

This is a later multi-user feature, not a current single-user acceleration priority.

## 6. Revised adoption matrix

| Project | License | Strongest relevant capability | Main limitation | Decision |
|---|---|---|---|---|
| Pyblish base | LGPL-3.0 | Modular collect/validate/extract/integrate publish pipeline | Not durable orchestration; LGPL obligations | **Prototype publish gate** |
| AYON core | Apache-2.0 | Addon architecture, publish conventions, DCC integration structure | Large ecosystem; heavy dependencies; premium Workflow addon | **Architecture reference** |
| Prism Pipeline 2 Free | LGPL-3.0 | Blender/ComfyUI companion, workfile versions, project folder templates | Product overlap; many plugins/features paid | **Optional companion, no core install** |
| Kitsu app/API | AGPL-3.0 | Team task tracking, reviews, versions, event/API integration | Heavy self-hosting and duplicate production model | **Future external connector** |
| AssetFurnace provenance | Apache-2.0 code | Model/component license policy, hashes, run sidecars | Must re-verify each model license and adapt schema | **Provenance design reference** |
| AssetFurnace process manager | Apache-2.0 code | Windows Job Objects, process-tree cleanup and orphan reconciliation | Needs careful cross-platform integration/testing | **High-value isolated reuse candidate** |
| AssetForge core patterns | MIT repository | Stage registry, capability resolver and serializable asset state | Pipeline runner itself is synchronous/non-durable; redaction defect | **Selected patterns only** |

## 7. Target architecture implication

The recommended platform structure remains:

- **One authoritative asset/metadata layer** — our existing central records and IDs.
- **One publish gate** — Pyblish-like plugins for collect, validate, extract, integrate/promote.
- **One durable job system** — handles queues, retries, restart recovery, scheduling and cancellation; it is not supplied by Pyblish.
- **Replaceable workers** — ComfyUI, Blender, AssetFurnace, future tools, each behind a stable adapter.
- **Optional collaboration connector** — Kitsu only if team production tracking becomes necessary.
- **Optional DCC companion** — Prism only if it solves a workflow still missing from the native Blender/ComfyUI integrations.

No separate library should write canonical records or promote outputs directly. Workers and publish plugins should write to job-scoped staging; approval and explicit promotion happen through the platform service.

## 8. What was done in this research pass

- Checked AYON core/launcher metadata and core README/development dependencies via GitHub.
- Checked Prism licensing, free/paid feature boundary, and Blender / ComfyUI plugin docs.
- Checked Kitsu repository license, API/SDK documentation and self-host infrastructure.
- Cloned Pyblish base into the isolated research vendor folder.
- Compiled Pyblish source on Python 3.11.
- Ran one four-plugin smoke publishing chain successfully.
- Created a scratch smoke script at `scratch_pyblish_smoke.py`.

## 9. What was deliberately not done

- No Prism, AYON, or Kitsu installations.
- No external database, service or project configuration created.
- No changes to `AutonomousPipeline`, `knowledge.db`, assets, previews or running services.
- No review of the other coding agent's in-progress work.
- No package installations.
- No Git commit or push.

## 10. Next independent technical action

After the other coding agent completes and its result is reviewed, pick the non-overlapping integration slice:
1. Map the current platform's QA/publish lifecycle to a Pyblish-like stage contract.
2. Prove a dry-run publish with test assets only: collect → validate → extract to scratch → report proposed promotion; do not write canonical DB.
3. Add the provenance metadata envelope and worker process lifecycle improvements where they fit the actual architecture.
