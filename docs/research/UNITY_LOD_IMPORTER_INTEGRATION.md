# Unity LOD Importer Integration

Updated: 2026-12-12  
Status: importer and bundle handoff implemented; synthetic-fixture runtime verification passed; production-asset acceptance remains open.

## Bundle contract

The mesh preparation worker emits a multi-file bundle in one job directory:

- <stem>_prep.glb: combined LOD0 geometry plus generated UCX collider meshes.
- <stem>_lod_metadata.json: sidecar containing lods[] and colliders[].
- <stem>_<mesh>_LOD0.glb, <stem>_<mesh>_LOD1.glb, ...: separate render meshes for each level.

Each LOD metadata entry contains:

- level: zero-based LOD index.
- file: sibling GLB filename, not an absolute or relative path.
- mesh_name: stable source mesh/object name.
- screen_relative_size: validated, descending threshold; LOD0 is 1.0.

The metadata collider names must match the UCX_* mesh object names in the combined prep GLB.

## Approved export handoff

The Gallery /api/export-unity route now prefers the newest mesh_optimize job for the same asset only when its job record has both approved=true and status="approved".

The handoff helper in AutonomousPipeline/tools/unity_lod_bundle.py:

- confines job output paths to the approved job directory;
- checks the prep/metadata filename pairing and all LOD files referenced by metadata;
- ignores the optional optimized duplicate GLB;
- copies the bundle as one preflighted operation;
- treats identical existing files as an idempotent export;
- refuses to overwrite any different existing file and rolls back files newly created during a failed copy.

If there is no approved LOD bundle, the Gallery retains the previous single-asset/game-ready export fallback. A bundle conflict is reported rather than silently falling back.

## Unity importer behavior

UnityAssetLab/Assets/Editor/StudioAutoPrefabImporter.cs watches Assets/StudioImport:

- skips individual _LOD<number>.glb files as prefab roots;
- detects <stem>_prep.glb plus <stem>_lod_metadata.json;
- validates contiguous LOD levels, identical mesh sets, safe sibling filenames, and decreasing thresholds;
- creates a real LODGroup with one renderer set per level;
- imports UCX colliders from the prep GLB as convex MeshColliders, enforcing Unity's 255-triangle convex limit;
- preserves existing unmarked or differently sourced prefabs;
- stores a source/metadata marker on prefabs it creates, so later rebuilds can update only the prefab it owns.

The manual menu action is Games-dev Studio → Rebuild Prefabs From StudioImport. Normal imports are also handled by the AssetPostprocessor.

## Verification evidence

- tests/test_unity_lod_bundle.py: 6 passed.
- Unity importer integration verifier: one LODGroup, three levels, two renderers per level, two convex UCX colliders, collider triangle counts 184 and 92, and collider/LOD0 bounds delta approximately 0.000244 m.
- Play Mode runtime probe: fresh report on 2026-12-12; automatic LOD selection matched the forced LOD images at all three levels (zero pixel difference within each pair), and the three LOD images were visually distinct.
- The generated importer prefab carries the expected GamesDevStudio.AutoPrefab.v1 ownership marker.
- Batch Studio Factory and asset-intake test groups are recorded in the Phase A–D completion report.

## Remaining acceptance boundary

The Unity fixture is synthetic: its Chassis is an icosphere and its Wheel_FL is a cylinder. The test proves the importer/bundle contract and runtime LOD selection, not the silhouette quality of a production vehicle or other library asset.

The current UnityAssetLab StudioImport folders do not yet contain production prep GLB + metadata + LOD bundles. The next real acceptance step is to export one explicitly approved production mesh-prep job into a staging import folder, inspect its actual mesh names/materials/scale/colliders, and only then accept the resulting prefab. Existing source assets and unmarked prefabs must remain untouched.


## Real-library LOD validation — 2026-12-12 (Sandbox only)

- Exercised the current mesh-prep pipeline against the real library asset `loba_lgnd_v21_spacepirate_w_LOD0out.obj` (`asset_id=char_6f67a69ef3d6`). The original OBJ was read-only; the job output is staged under `AutonomousPipeline/logs/studio_jobs/opt_00a6ad84/` and remains `awaiting_approval`.
- Fixed two real-asset defects exposed by the first run: (1) duplicate BMVert references from Blender's `geom_interior + geom_unused` result are now deduplicated by object identity before `bmesh.ops.delete`; (2) convex-hull numeric overshoot is clamped to the original source mesh bounds. Regression assertions were added to `tests/test_phase8_game_asset_prep_worker.py`; Phase 8 worker suite: **23 passed**, including the headless Blender fixture.
- Current staged output: LOD0 **46,869** triangles; LOD1 **23,433**; LOD2 **11,714**. UCX collider: **186** triangles. `validate_prep_bundle()` reports `structural_ok=true`, no failures/unverified checks, and exact collider/LOD0 bounds match (`bounds_max_delta=0.0`). Metadata thresholds: 1.0 / 0.5 / 0.25.
- Copied only the generated five-file bundle into the isolated `Sandbox/LODGroup_UnityAssetLab_Validation/Assets/StudioImport/RealLoba/` test folder. The Sandbox importer source SHA-256 matches the active `UnityAssetLab/Assets/Editor/StudioAutoPrefabImporter.cs`. Unity 6000.6.10f1 batch import succeeded (exit 0) and generated `Assets/StudioPrefabs/RealLoba_LODGroup.prefab`; no production UnityAssetLab folder was changed.
- Runtime verification used the graphics-enabled Unity path (not `-nographics`). It confirms one LODGroup, three levels, one renderer per level, one convex collider (186 triangles), six material slots per renderer, transition heights 0.5 / 0.25 / 0, and automatic-vs-forced LOD image differences of zero at screen heights 0.75 / 0.375 / 0.125 (Ultra quality, LOD Bias 2.0). Same-pose visual distinction checks passed: LOD0-vs-LOD1 pixel difference 2,005; LOD0-vs-LOD2 2,925. Foreground pixel counts 4,957 / 1,253 / 156; unique color count reached the probe's 64-color cap for all levels.
- Hardened the Sandbox visual probe so flat/blank frames cannot pass: it now requires multiple unique colors, counts foreground against the dominant background color, and checks LOD0 vs LOD1/2 visual distinction at a common camera pose. A prior `-nographics` run produced flat gray images and was explicitly rejected as invalid visual evidence.
- Initial untextured run (superseded by the material-recovery correction below): the imported LODGroup size was 72.5105 Unity units and flagged scaleReviewRequired=true; no unit conversion was guessed. At that stage the missing unused.mtl and _images location prevented the first job from embedding the six sibling albedo images. That first output is not the textured candidate and must not be approved. Scale calibration remains an open production-acceptance requirement.
- No source asset, knowledge.db, production prefab, or original import folder was modified. No approval state was bypassed; `opt_00a6ad84` remains awaiting human approval. No commit or push.


## 2026-12-12 correction — Recoverable Loba texture sidecars

- Follow-up inventory found the six referenced albedo images in the asset's sibling `textures/` folder. The OBJ points to `_images/...` and `mtllib unused.mtl`, while `unused.mtl` and `_images/` are absent. The first job `opt_00a6ad84` therefore had material slots but no embedded images and is superseded for acceptance.
- Added `_stage_obj_with_recovered_materials()` to `tools/studio_job_runner.py`. For an OBJ with one missing MTL, it stages a copy inside the job directory, discovers every referenced image in the sibling `textures/` folder, generates the missing MTL, and invokes Blender on the staged copy. It fails closed if any referenced image is missing, does not override an existing MTL, and never writes beside the original source. Four focused tests cover recovery, no override, partial texture failure and no-MTL input.
- New proper runner job `opt_ca67ea1d` completed and remains `awaiting_approval`. Its `material_recovery` record confirms `source_modified=false`. All three LOD GLBs and the prep GLB contain 6 materials, 6 textures and 6 embedded images; `missing_image_files=[]`. Bundle structural validation passes with zero failures/unverified checks and UCX=186 triangles, bounds delta 0.0.
- SHA-256 hashes of the prep GLB, metadata and all three LOD GLBs from the runner job exactly match the independently staged material-recovery run, confirming reproducibility. Original OBJ SHA-256 remains `0a28572f317c70ba7788769676f0ce7914ed39c46c379b8c416e8812c22bc340`.
- Unity Sandbox import of the textured bundle created `RealLoba_Textured_LODGroup.prefab`; graphics-enabled runtime probe passed automatic LOD selection and distinctness with actual imported materials preserved. It reports 18 material instances across three LODs, all 18 bound to textures (six unique albedo textures), and the same scale review flag (LODGroup size 72.5105).
- Focused regression suite now: `tests/test_asset_intake_workflow.py`, `tests/test_publish_gate`, `tests/test_phase8_game_asset_prep_worker.py`, `tests/test_studio_job_runner_material_recovery.py` => **48 passed**.
- Remaining production acceptance blocker is source-unit calibration only; no scale factor has been assumed. Job `opt_ca67ea1d` is the textured candidate to review; do not approve the older untextured `opt_00a6ad84`.
