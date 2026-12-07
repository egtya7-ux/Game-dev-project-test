# Safe Cleanup & Reversible Quarantine Manifest (`G:\Games-dev`)
**Date:** 2026-12-06 | **Policy:** Zero Permanent Deletions — Reversible Quarantine + Verified Backup Only

## 1. Executed Reversible Quarantine Actions

| # | Original Path | Reason | Dependency Search Result | Canonical Replacement | Backup Path | Quarantine Path | Recovery Procedure |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | `G:\Games-dev\antigravity_blender_link.py` | Obsolete early 146-line Blender socket script; lacks `gpu_guard`, `compliance_gate` compliance, and structured schemas. | `Select-String` across `AutonomousPipeline\*.py`, `AutonomousPipeline\tools\*.py`, and `Assets\_Pipeline\*.py` returned **`0` references**. | `blenderwright 3.1.1` MCP (`9876`, `32` live toolsets) + `game_asset_prep_worker.py` / `blender_factory_worker.py`. | `G:\Games-dev\AutonomousPipeline\logs\cleanup_backups\antigravity_blender_link.py.bak` | `G:\Games-dev\AutonomousPipeline\_quarantine_noncompliant\superseded_helpers\antigravity_blender_link.py` | `Copy-Item "G:\Games-dev\AutonomousPipeline\logs\cleanup_backups\antigravity_blender_link.py.bak" "G:\Games-dev\antigravity_blender_link.py" -Force` |

## 2. Blender 5.3 Preferences Backup (Before Enabling Built-ins)
- **Checked Path:** `C:\Users\mrfad\AppData\Roaming\Blender Foundation\Blender\5.3\config\userpref.blend`
- **Pre-Change State:** Directory did not exist yet (Blender 5.3 was running on factory defaults). Backup directory created at `G:\Games-dev\AutonomousPipeline\logs\blender53_config_backup_20261206\`.
- **Recovery Procedure:** Delete `...\Blender\5.3\config\userpref.blend` or run `blender --background --python-expr "import bpy; [bpy.ops.preferences.addon_disable(module=m) for m in ('rigify','node_wrangler','bl_ext.blender_org.cell_fracture')]; bpy.ops.wm.save_userpref()"`.

## 3. Explicitly Untouched / Protected Items (Zero Mutations)
- **Original 3D/2D/Audio Assets & `knowledge.db`:** `3,131` assets, `975` queued rows, `8` `manual_user_locked=1` items — untouched.
- **Unused External Source Repos (`G:\Games-dev\Tools\`):** `UniRig`, `AutoRemesher`, `AutoTPose`, `material-maker`, `stable-fast-3d`, `StableGen`, `Mat-Baker`, `open_painter`, `Game-Asset-Manager`, `procedural-music-generator` — preserved untouched.
- **Python Environments & Model Weights:** `Tools\ComfyUI\.venv` (`torch 2.7.1+cu128`), `Tools\ComfyUI\.venv_cu130` (`torch 2.14.1+cu130`), `AutonomousPipeline\.venv`, and all `15.4 GB` HuggingFace weights — preserved untouched.
- **Legacy `Assets\_Pipeline\` Workers:** `_blender_lookdev_worker_v2.py`, `_blender_qa_5of5_worker_v2.py`, `_master_blender_thumb_worker.py` — preserved because legacy `strict_original_relink.py` and `batch_certify_5of5_qa.py` still reference them.
