# Asset Library Deep Audit & Preparation Strategy (`G:\Games-dev`)
**Date:** 2026-12-06 | **Source:** Read-Only Audit of `Assets\_Pipeline\knowledge.db?mode=ro` (Zero Mutations)

## 1. Complete Verified Library Inventory (`3,131` Assets | `130.89 GB`)

| Top Category | Asset Count | Disk Size (GB) | Share |
| :--- | :---: | :---: | :---: |
| `02_3D_Assets` | `1,820` | `44.62 GB` | `58.1%` |
| `05_Textures_Materials` | `659` | `38.70 GB` | `21.0%` |
| `04_Audio_Music` | `456` | `2.92 GB` | `14.6%` |
| `01_2D_Assets` | `153` | `10.60 GB` | `4.9%` |
| `06_Engine_Packages_Tools` | `23` | `30.82 GB` | `0.7%` |
| `03_Animations_Rigging` | `20` | `3.23 GB` | `0.6%` |
| **TOTAL** | **`3,131`** | **`130.89 GB`** | **`100%`** |

## 2. Health, Integrity & Quality Findings
- **Disk Integrity:** `MISSING_SRC_ON_DISK = 0` | `NO_PREVIEW_FLAG = 0` | `PRAGMA integrity_check = ok` | `manual_user_locked = 8`.
- **Quality Scores & QA:** `Score=5 (qa_verified=1)`: `1,262` | `Score=5 (qa_verified=0)`: `1,752` | `Score=4`: `93` | `Score<=3`: `24`.
- **Relink & Format Health:** `RELINKED_PASS`: `707` | `UNCHECKED`: `1,325` | `EXTERNAL_FORMAT_XPS_PMX`: `483` | `NEEDS_HY3D_PAINT`: `389` | `RESCUED_RECLASSIFIED`: `114` | `CORRUPT_3D_AUDIT`: `111` | `RELINK_FAILED`: `2` (locked).
- **Top File Formats:** `.png` (`1,481`), `.blend` (`1,238`), `.fbx` (`668`), `.usdc` (`613`), `.mtlx` (`612`), `.xps` (`377`), `.tga` (`371`), `.obj` (`354`), `.wav` (`330`), `.jpg` (`225`), `.ogg` (`106`), `.dds` (`89`), `.psd` (`86`), `.ascii` (`72`), `.flac` (`64`).
- **Duplicates & Incomplete Metadata:** `42` duplicate name groups (`99` total rows, e.g., `mua3` ×9, `rhino` ×4, `thanos` ×4, `war` ×4, `ultraman` ×3, `rin` ×3); `1,347` assets carry `missing_json` flags; `76` `user_flagged`; `4` `has_archives=1`.
- **Reprocess Queue (`975` Queued — Untouched):** `hunyuan_paint` (`382`), `factory_rerun_relink_textures` (`243`), `factory_rerun_cleanup` (`144`), `factory_rerun` (`109`), `verify_rig_in_original_then_rerun` (`95`), `regenerate_audio_sample` (`1`), `restore_from_original_rerun` (`1`).

## 3. Critical Risks Identified
1. **100% `UNKNOWN` License Metadata (`3,131 / 3,131`):** Every row currently has `license = 'UNKNOWN'`. Multiple packs are visibly third-party copyrighted IP rips (`Marvel_Mega_CoC`, `Killzone_Shadow_Fall`, `mua3`, `thanos`, `ultraman`). **Action:** Never export `UNKNOWN` or IP-restricted assets into commercial Unity builds; tag commercial provenance (`cc0`, `mit`, `purchased_store`, `studio_original`, `reference_only_ip_restricted`) before production export.
2. **Legacy FBX Format Failures (`23+` Corrupt Entries):** Blender 5.3 rejects ASCII FBX and binary FBX `v6100` (`must be 7100 or later`). **Action:** Use open-source `assimp` / `FBX2glTF` (BSD-3/MIT) as a non-destructive pre-converter into staged `.glb` when rescuing legacy `.fbx` assets.
3. **XPS/PMX External Packs (`483` Assets):** Properly isolated as `EXTERNAL_FORMAT_XPS_PMX` — keep deferred unless a specific asset is needed and legally cleared.

## 4. Recommended Open-Source Library Automation Pipeline
1. **License & Deduplication Triage:** Existing `perceptual_dedup.py` (pHash) + `unified_search.py` (`FTS5` + CPU `txtai 8789`) + a future read-first license-classification pass (`commercial_safe` vs `reference_only`).
2. **3D Prep & Optimization:** `blender_factory_worker.py` (artist texture preservation) → `game_asset_prep_worker.py` (`LOD0–LOD2`, `UCX_` convex colliders, wheel pivots, URP `MaskMap`) → **`@gltf-transform/cli 4.5.1` + `meshoptimizer`** (`EXT_meshopt_compression` for `60–75%` smaller `.glb` files) → Unity `glTFast 6.10.1` (`StudioAutoPrefabImporter.cs`).
