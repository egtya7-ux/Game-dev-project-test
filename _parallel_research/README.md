# Parallel Research Workbench — Index
**Updated:** 2026-12-10  
**Root:** `G:\Games-dev\_parallel_research`

This directory contains independent open-source research and isolated proofs of concept. It is deliberately outside the main `AutonomousPipeline` repository.

## Deliverables

| `OTHER_AGENT_REVIEW_20261210.md` | Independent review of the completed coding-agent batch, fresh tests, factual corrections and prioritized fixes | Completed |

| File / Folder | Purpose | Current status |
|---|---|---|
| `OSS_REUSE_INTEGRATION_BLUEPRINT_20261210.md` | Initial open-source candidate matrix and target architecture | Completed |
| `EXTERNAL_REPO_SOURCE_AUDIT_20261210.md` | Source-level audit of AssetFurnace and AssetForge | Completed |
| `PRODUCTION_TRACKING_AND_PUBLISHING_OSS_RESEARCH_20261210.md` | AYON, Prism, Kitsu and Pyblish comparison | Completed |
| `PUBLISH_GATE_PROTOTYPE_REPORT_20261210.md` | Publish Gate architecture, safeguards, limitations and validation results | Completed; 7 tests pass |
| `publish_gate_prototype\` | Working Pyblish-based collect/validate/extract/dry-run CLI prototype | Executable; isolated |
| `vendor\assetfurnace\` | Shallow AssetFurnace source checkout for study | Read-only research copy |
| `vendor\AssetForge\` | Shallow AssetForge source checkout for study | Read-only research copy |
| `vendor\pyblish-base\` | Pyblish Base source checkout used by the prototype | Read-only research copy |
| `scratch_pyblish_smoke.py` | Minimal Pyblish four-stage smoke script | Passed |

## Findings that should influence the platform

1. Keep one authoritative asset identity, metadata layer and canonical library. Do not introduce another asset database.
2. Put long-running generation/3D execution behind durable worker adapters; ComfyUI and Blender remain specialist engines.
3. Use a separate publishing/QA boundary after generation: collect → validate → stage/extract → explicit human-approved promotion.
4. Preserve hashes, model/backend versions, source revisions and per-component license provenance.
5. On Windows, process-tree ownership and orphan-worker cleanup matter for Blender/Python jobs and GPU memory.
6. Use Pyblish as a focused publish-gate prototype candidate only; it is LGPL-3.0 and does not replace durable scheduling.
7. Do not wholesale adopt AssetFurnace or AssetForge. Borrow only reviewed capabilities. AssetForge's current nested-list secret-redaction behavior is unsafe.
8. Treat AYON and Prism primarily as architecture/UX references or optional external companions; consider Kitsu only for a future multi-person production-tracking connector.

## Fast test commands

From PowerShell:

    Set-Location 'G:\Games-dev\_parallel_research'
    $env:PYTHONPATH = (Get-Location).Path + ';' + (Join-Path (Get-Location) 'vendor\pyblish-base')
    python -m compileall -q '.\publish_gate_prototype'
    python -m unittest discover -s '.\publish_gate_prototype\tests' -v

Expected current result: **7 passed**.

End-to-end demo:

    python '.\publish_gate_prototype\examples\generate_demo.py'
    python -m publish_gate_prototype.cli --manifest '.\publish_gate_prototype\examples\demo_manifest.json' --input-root '.\publish_gate_prototype\examples\demo_input' --staging-root '.\publish_gate_prototype\scratch_staging_cli'

A successful run creates a staged package and promotion-plan.json. It must continue to report `promotion_authorized=false` and `published=false`.

## Scope and safety

- No files in `G:\Games-dev\AutonomousPipeline` were touched.
- No central DB, previews, canonical assets or running services were touched.
- The other coding agent's in-progress work was not opened, reviewed or modified.
- No dependencies were installed in the shared Python environment.
- The cloned repositories are isolated, shallow research copies; none has been integrated into the project.
- No commit or push was made.

## Next step when the user says the other agent has finished

Only then review its delivered files and tests. Compare its architecture and changed-file map against these independent findings, agree on non-overlapping files, and choose one integration slice. A suitable first candidate is a publish-gate dry-run mapped to the platform's existing Asset Intake/review service—never a second DB or a direct canonical write.
