# Changelog

## 2026-12-13 — Preview Review + LOD Approval Fixes (Live Verified)

### Fixed: Preview Review Queue (Gallery 8765)
- **Problem:** `select_best_preview` اقترح بدائل خاطئة/فارغة دائماً.
- **Fix:** 
  - `studio_image_agent.py` — استبعاد الصورة الحالية؛ حقل `recommendation_status` (`HAS_CANDIDATE` / `NO_CANDIDATE_FOUND` / `MULTIPLE_GROUPS`).
  - `layer3_build_studio_gallery.py` — زر "اعتماد" يُعرض فقط عند `HAS_CANDIDATE`.
- **Verification:** Gallery rebuilt (`--force`), server restarted, API returns accurate statuses live.

### Fixed: LOD Approval UI (Control Center 8787)
- **Problem:** زر الاعتماد لم يكن موجوداً في الواجهة الدائمة.
- **Fix:**
  - `studio_job_runner.py` — `list_recent_jobs` يدمج وظائف القرص (تبقى بعد إعادة التشغيل).
  - `studio_dashboard_ui.py` — قسم دائم "الوظائف المنتهية بانتظار اعتمادك" مع زر اعتماد لكل وظيفة.
- **Verification:** `/api/jobs/recent` يعيد 15 وظيفة بما فيها `opt_c1ea3bbf` awaiting_approval.

### Fixed: Blender Path Resolution
- `game_asset_prep_worker.py:35-46` — `_resolve_blender_exe()` يبحث WindowsApps MSIX كبديل.

### Scale Calibration (User Provided)
- Source OBJ bounds `[43.6045, 24.0742, 72.5010]` ≈ user dimensions `[43.6, 24.1, 72.5]` → factor **1.0**.

### AssetFurnace + ComfyUI Weights
- Pixal3D 14GB present, FLUX/Qwen/SkinTokens in HF cache, ComfyUI 1136 nodes — no re-download needed.

### Verification
- Full suite: 429/429 passed, exit 0.
- py_compile: all modified files OK.
- Services restarted: Gallery 8765, Control Center 8787.

## 2026-12-12 — Gates 1–7 Completion (A+B+C+D Documentation Update)

### Completed Gates
- **Gate 1:** Supervisor no-LLM cycle verified (exit 0).
- **Gate 2:** Monitored single LLM turn (ministral-8b-16k, VRAM peaked ~7.6 GB/8 GB, unloaded after turn). Status=OK.
- **Gate 3:** Hunyuan3D-2.1 first low-VRAM PBR inference on magnum_44.obj. Output: magnum_44_hy3d_first_lowvram.glb (1,131,920 bytes, glTF v2). License hash-bound receipt present.
- **Gate 4:** Asset Intake contract design (dry-run only, no writes). 115 tests passed.
- **Gate B:** LOD staging contract verified. Unity LOD bundle tests 6/6 passed. Production bundle opt_ca67ea1d (textured, 6 textures/LOD) awaiting approval. Scale calibration unresolved.
- **Gate E:** Gallery visual review queue functional. 14/14 preview tests passed. Human visual pass pending.
- **Gate F:** AssetFurnace observer (4 GET-only tools) validated against live studio. 6/6 tests passed.
- **Gate G:** Documentation consolidation + commit + push to origin/main.

### Verification
- Full suite: 429/429 passed, exit 0.
- py_compile: passed.
- git diff --check: passed (line-ending warnings only).

### Remaining Human-Gated Items
1. Scale calibration (LODGroup size 72.51 Unity units).
2. Metadata regeneration (opt_ca67ea1d metadata JSON truncated).
3. Production asset approval (opt_ca67ea1d awaiting_approval).
4. Human visual pass (11 preview review records).
5. AssetFurnace backend download (Pixal3D, 8.6 GB).
6. Batch Hunyuan3D paint (389 untextured models).

### Files Modified
- docs/memory/MAIN_AGENT_LOG.md (Semantic/Episodic/Procedural memory updated)
- CHANGELOG.md (this entry)
- SYSTEM_TOOLS_INDEX.md (updated)
- docs/ROADMAP_AND_TEMPLATES.md (gate statuses updated) (`G:\Games-dev`)

السجل الزمني الموحد للإصدارات، الترحيلات، الأرشفة، وتحديثات البنية في مشروع `Games-dev`.

---


## 2026-12-12 - Approved LOD bundle handoff, Unity LODGroup importer, and Hunyuan license acceptance

### Changed
- Integrated a hash-bound Tencent Hunyuan3D-2.1 license/Notice acceptance receipt. The deprecated CLI flag can no longer bypass the receipt; the first low-VRAM PBR inference remains separately gated and was not run.
- Added safe discovery and copying of the newest explicitly approved mesh-optimize LOD bundle into UnityAssetLab StudioImport. The handoff validates job approval, path containment, metadata references, and file conflicts; it never overwrites a different existing import file.
- Updated StudioAutoPrefabImporter to consume prep GLB + LOD metadata + sibling LOD GLBs, build a real LODGroup and convex UCX colliders, and preserve unmarked or differently sourced prefabs.
- Archived and removed the obsolete prototype builder from the Sandbox validation project's active Assets/Editor folder after preserving a backup.

### Verification
- Approved Unity LOD bundle helper: 6 passed.
- Asset-intake/control-center/orchestrator/studio integration group plus LOD bundle tests: 155 passed, 2 skipped.
- Batch Studio Factory safety + launcher process-identity tests: 21 passed.
- Phase 8 mesh-prep + Phase 9 resource-orchestrator tests: 33 passed; the Blender 5.3 test_06 fixture also passed independently.
- Hunyuan bridge + studio end-to-end tests: 12 passed.
- Unity importer fixture: 1 LODGroup, 3 LOD levels, 2 renderers per level, 2 convex UCX colliders; fresh Play Mode report confirms automatic LOD selection at all three levels and visually distinct LOD images.
- No production source asset was processed, no production Unity prefab was overwritten, no knowledge.db mutation or PBR inference was performed, and no commit/push was made.

### Remaining boundary
- The Unity LOD runtime fixture is synthetic (icosphere Chassis and cylinder Wheel_FL); production-asset silhouette/material/scale acceptance remains open.
- The Gallery export route is covered by helper tests, but no real approved production job has yet been exported into UnityAssetLab.
- Hunyuan license acceptance is recorded for local project scope; external distribution conditions still apply, and the first RTX 5060 8 GB inference requires separate explicit approval.

## 2026-12-08 - LOD/UCX fixture verification

### Changed
- `game_asset_prep_worker.py` now exports original static LOD0 meshes when reduced LOD generation is disabled, matches reconstructed UCX colliders against imported source mesh names, and exports rigged meshes with their armatures while skipping decimation.
- Phase 8 tests now inspect GLB JSON nodes for the default, LOD-disabled, and rigged temporary fixtures.

### Verification
- Phase 8 test module: 6/6 passed, including Blender 5.3 headless temporary fixtures.
- Phase 9 resource orchestrator tests: 4/4 passed.
- Python compilation and `git diff --check` passed for the changed worker and Phase 8 test.
- No library assets or UnityAssetLab files were changed. This does not establish Unity `LODGroup` integration or visual acceptance.

## [2026-12-07 — Documentation Consolidation] — توحيد مراجع الأدوات ومنظومة البرامج وأرشفة تقارير المعمارية

### Changed
- تحديث `SYSTEM_TOOLS_INDEX.md` ليكون خريطة الاستخدام والارتباطات الحالية، مع الفصل بين وجود الأداة وإعدادها ودمجها والتحقق التشغيلي وقبول الجودة. يوضح مسار `blender_lod_meshopt` وضغط `meshopt`، ولا يعتبر نسبة الضغط أو نجاح التصدير قبولاً نوعياً.
- توسيع `ARCHITECTURE_AND_GOVERNANCE.md` بجرد مؤرخ للبرامج، وإضافات Blender وعقد ComfyUI وحزم Unity وMCPs وإضافات/مهارات المستخدم، مع توثيق مواضع الخلافات وحدود الأدلة.
- تحديث `README.md` و`ROADMAP_AND_TEMPLATES.md` لتمييز الأرقام التاريخية عن الحالة الحية، وتسجيل تعارض Cinemachine وخطوات بدء مراجعة `UnityAssetLab` دون تعديل مستودعه.
- نقل تقارير `docs/architecture/` التسعة بعد دمج المراجع الأساسية إلى `docs/_archive_docs/architecture/` المحلي المستبعد من Git. النقل أرشفة قابلة للاسترجاع؛ لم تُحذف تقارير المصدر.
- إزالة مخرجات Archify المؤقتة الثلاثة المتفق عليها فقط مع الإبقاء على `candidate.json`.

### Verification
- `git diff --check` returned exit `0`; no code tests were run for this documentation-only change.
- فُحصت manifest وlock وإصدار Unity ومجلدات الإضافات ومصادر MCP بالقراءة فقط؛ لا يعني ذلك تشغيل Unity أو Blender أو MCP.
- تأكد أن مستودع `UnityAssetLab` بقي دون تعديل من هذه المهمة؛ خط الأساس فيه تغييرات سابقة staged/unstaged/untracked، لذلك تُؤجل أي كتابة إليه.
- لم تُشغّل اختبارات الإنتاج أو GPU ضمن تنظيف التوثيق؛ انظر أدلة الفحوص الفعلية في سجل المهمة قبل اعتماد أي ادعاء تشغيلي.

## [2026-12-07 — Phase 10 / Unified Action Studio] — لوحة التوليد والترميم الموحّدة، ربط LocalAI v5.2.0، الفحص الهندسي العميق، ومعرض القوالب التفاعلي

### Added & Verified
- **لوحة التحكم الموحّدة العربية (4 صفحات عملية على `http://127.0.0.1:8787/`):**
  - إنشاء [studio_dashboard_ui.py](file:///G:/Games-dev/AutonomousPipeline/studio_dashboard_ui.py) و[studio_job_runner.py](file:///G:/Games-dev/AutonomousPipeline/tools/studio_job_runner.py) و[studio_repair_engine.py](file:///G:/Games-dev/AutonomousPipeline/tools/studio_repair_engine.py) مع تحويل `/unified` تلقائياً (`302`) إلى `/`.
  - **صفحة الترميم وإصلاح المكتبة:** جرد موحّد للأصول المبلّغ عنها (`75`) + المكتشفة تلقائياً (`686` ناقص PBR · `35` شخصية بدون هيكل · `789` مجسم للتنظيف والتحسين · `659` خامة MaskMap) مع تمييز العناصر التي تملك خامات وهياكل أصلية، وفاحص هندسي عميق لملفات `GLB` (`_inspect_glb_deep`: المثلثات، النقاط، `UV`، الصور المدمجة، `Skins`، والأبعاد بالمتر).
  - **مقارنة (قبل / بعد) واعتماد صريح (`awaiting_approval`):** لا تعديل على الملفات الأصلية أو `knowledge.db` قبل موافقة المستخدم عبر `POST /api/jobs/<id>/approve` (مع حفظ نسخة احتياطية في `_studio_backup/` وتحديث فوري للبطاقة ومعرض `GALLERY.html` واقتراح الخطوة التالية) أو التجاهل عبر `/discard`.
  - **تعميم اختيار النموذج المنفّذ (`/api/models/catalog`):** 6 فئات (`image_gen`, `pbr_paint`, `llm_analysis`, `qa_fix`, `mesh_cleanup`, `rigging`) تعرض الدقة المتوقعة والوقت التقريبي والقدرة المطلوبة مع عدّاد زمن حقيقي وخطوات بعلامة `✓`.
- **تثبيت وربط `LocalAI v5.2.0` على الرام (`32GB DDR5`):**
  - تثبيت `Tools/LocalAI/local-ai.exe` ومحرك `windows-llama-cpp` ونموذج `qwen2.5-1.5b-instruct-q4_k_m.gguf` (`1.04 GB`)، ربطه كمزود أول (`localai_ram`) في [hybrid_gateway.py](file:///G:/Games-dev/AutonomousPipeline/hybrid_gateway.py)، والتحقق الحي من استجابته (`200 OK` بالعربية).
- **توليد الصور والإكساء ومعرض قوالب ComfyUI (`274/274`):**
  - تنزيل `sd_xl_turbo_1.0_fp16.safetensors` (`6.94 GB`) وتثبيت `gguf 0.19.0` دون المساس بـ `torch 2.7.1+cu128`، والتحقق الحي من توليد الصور (`23.0s` بعد `comfy_free()`) وإكساء `Hunyuan3D-2.1` وتصوير المخرجات بـ `F3D` (`768×768`).
  - استعادة جميع معاينات قوالب ComfyUI المجانية (`274/274` — إزالة `458` قالباً مدفوعاً) مع `95` معاينة تفاعلية (`80` شريط سحب `compareSlider` + `14` `hoverDissolve` + `6` مشغلات `.mp3`).
- **إصلاحات التوافق والـ Gallery:**
  - تبديل ضغط `gltf-transform` إلى `--compress false` لضمان توافق ملفات `.glb` مع Windows 3D Viewer وBlender 5.3 وUnity.
  - إضافة شريط التنقل الموحّد وإصلاح فاحص الصور غير المتزامن وزر الإصلاح التلقائي في [layer3_build_studio_gallery.py](file:///G:/Games-dev/Assets/_Pipeline/layer3_build_studio_gallery.py).

---

## [2026-12-06 — Phase 8 Stage 0 & Stage 1] — التحقق من البنية التحتية، الجرد الشامل للبوابات الأربع وAntigravity، وتدقيق جاهزية إنتاج الألعاب

### Audited & Documented (Zero Production Mutations)
- **Stage 0 (Infrastructure Verification):** إعادة التحقق الحي من `.venv_cu130` (`Python 3.11.0`, `torch 2.14.1+cu130`, `nvcc 13.5.37` مع `MSVC 14.52.37025`, `custom_rasterizer_kernel.cp311-win_amd64.pyd` + `mesh_inpaint_processor.cp311-win_amd64.pyd` وتشغيلهما الحي على `RTX 5060`: `HITS=496`)، توثيق التعديل والرجوع العكسي لـ `rasterizer.h`، الحفاظ التام على `Tools/ComfyUI/.venv` (`torch 2.7.1+cu128`) وتعريف `610.88`، فصل طبقات التحقق الخمس في Visual QA، وتوثيق ذاكرة GPU (`1,077 MiB` مستخدمة لسطح المكتب فقط، `gpu.lock=False`).
- **Stage 1 (Four-Portal + Antigravity Inventory):** جرد فعلي لبوابات Blender `5.3.0` (`8` إضافات مفعّلة مقابل `7` على القرص غير مفعّلة)، ComfyUI (`3` عقد مخصصة، `0` نماذج diffusion 2D في `models/`، `15.4 GB` في HF cache)، Unity `6000.6.10f1` (`Cinemachine 6.6.0`, `Timeline 6.6.0`, `Splines 2.9.2`, `10` وحدات MCP، و`0` سكربتات لعب)، Visual Studio 2026 (`18.12`, `39` امتداداً)، وAntigravity (`14` MCP، `16` إضافة [`2` مفعّلة/`14` معطّلة]، `22` مهارة مستخدم، `16` مهارة مدمجة).
- **Stage 1B–1E (Gameplay Matrix, Tool Research & Architecture Design):** بناء مصفوفة قدرات TPS/Action/Driving لـ 12 مجالاً (`A–L`)، تقييم المرشحين وتراخيصهم التجارية، مصفوفة التداخل والتوجيه بدون تبديل صامت، وتصميم معمارية الإنتاج ذات المراحل التسع وخارطة الطريق (`CONDITIONALLY_READY`).

---

## [2026-12-06 — Phase 6/7 Deferred Tasks & Stage 8] — بيئة `.venv_cu130` المعزولة وإعادة بناء نوى Hunyuan3D + الفحص البصري الحي

### Added & Verified
- **بيئة ComfyUI المعزولة (`Tools/ComfyUI/.venv_cu130`):**
  - إنشاء بيئة Python `3.11` معزولة بـ `PyTorch 2.14.1+cu130` و`torchvision 0.29.1+cu130` و`torchaudio 2.11.0+cu130` ومتطلبات `ComfyUI` و`xatlas` و`trimesh` و`pybind11` و`ninja` مع الحفاظ التام على `Tools/ComfyUI\.venv` (`torch 2.7.1+cu128`) ونسخة التراجع `AutonomousPipeline/logs/comfyui_venv_rollback_freeze.txt` (`192` حزمة) دون أي تعديل.
  - تثبيت مترجم CUDA الرسمي عبر حزم NVIDIA PyPI داخل `.venv_cu130` دون الحاجة لصلاحيات مسؤول ودون المساس بتعريف NVIDIA `610.88` (ترقية `nvidia-cuda-nvcc` إلى `13.5.37` لتجاوز عطل `cudafe++ 0xC0000005` مع ترويسات `MSVC 14.52.37025` في VS 2026، وإضافة حارس `#ifdef __CUDACC__` متوافق عكسياً في `rasterizer.h`).
  - إعادة بناء وتثبيت **`mesh_inpaint_processor.cp311-win_amd64.pyd`** و**`custom_rasterizer_kernel.cp311-win_amd64.pyd`** (هدف `sm_120` لـ `RTX 5060`) مع التحقق التنفيذي الحي على الكرت (`custom_rasterizer.rasterize` → `FI_SHAPE=(64,64)`, `HIT_PIXELS=496`, `VRAM_ALLOC_AFTER_CLEANUP_MB=0.0`).
- **التحقق الحي من الفحص البصري (`attach_visual_qa_result` + `run_ollama_vision_qa`):**
  - تنفيذ اختبار حي على معاينة `Assets/_Thumbnails/bw_018b2fbd-340.png` وملف `UnityAssetLab/Assets/StudioPrefabs/magnum 44_obj.prefab` عبر `qwen35-08b-vision:latest` (`/api/chat`, `think=False, format='json'`) تحت `gpu_guard`: زمن **`4.51s`**، عقد JSON مكتمل `9/9`، `ATTACHED_WORKFLOW_STATUS=needs_manual_review` (`GAME_READY=False`)، وتفريغ VRAM نظيف (`3461 → 3460 MiB`) ثم إيقاف Ollama.
- **فحص حزم Unity الاختيارية (`Convai SDK`, `Ultimate Preview`):** تأكيد عدم وجود نسخ محلية مخبأة (`0` تطابقات في `Asset Store-5.x` و`Unity\cache` و`Assets\06_Engine_Packages_Tools` و`00_Inbox_Downloads`).
- **بوابات الأمان:** `PRAGMA integrity_check=ok`، `Assets=3,131`، `locked=8`، `reprocess_queue=975 queued`، `gpu.lock=False`، `compliance_gate=passed`، `supervisor.py --once --no-llm=OK`.

---

## [2026-12-06 — Phase 7] — مسارات العمل النشطة عبر البوابات (`Unity + Visual Studio + Studio Pipeline`)

### Added & Verified
- **مسارات العمل النشطة عبر البوابات (`AutonomousPipeline/tools/cross_portal_workflows.py`):**
  - **Workflow A (`unity_csharp_compile_diagnose`):** ترجمة وتشخيص C# محدد المهلة عبر `MSBuild 18.12` / `.NET SDK 11.0.100` مع إخراج معزول (`BaseIntermediateOutputPath`/`OutputPath`)، تحليل أخطاء وتحذيرات المترجم (`CS*`/`MSB*`)، والفصل بين `source_code_error` و`infrastructure_failure`. تم التحقق الحقيقي الحي على مشروع C# سليم (`rc=0`) وآخر معيب (`CS0103`).
  - **Workflow B (`unity_asset_import_verify`):** فصل المراحل الست (`source_exists` → `import_completed` → `prefab_generated` → `prefab_structure_valid` → `materials_linked` → `game_ready`) مع فاحص YAML حتمي للـ `.prefab` (`inspect_unity_prefab_yaml`) تم التحقق منه حياً على `magnum 44_obj.prefab`.
  - **Workflow C (`unity_development_validation`):** ربط الترجمة بالاستيراد مع إيقاف مرحلة Unity عند فشل الترجمة، عدم إعادة محاولة أخطاء الكود الحتمية، وإرفاق عقد Visual QA (`attach_visual_qa_result`) دون تجاوز الفشل الحتمي.
- **نقطة `GET /api/workflows` في `control_center.py` (`8787`)** لعرض المسارات الجاهزة وسجل التشغيل.
- **التحقق من سلامة اختبار Phase 6 (`Stage 0`):** تأكيد أن تعديل `test_phase4_calibration_and_requalification.py` حدّث رقم الإصدار فقط (`REGISTRY_VERSION`) مع بقاء التحقق الفعلي لاكتشاف `qwen35-08b-vision:latest` سليماً.
- **اختبارات المرحلة 7 (`tests/test_phase7_cross_portal_workflows.py`):** `4/4 OK` (`56/56 OK` عبر المراحل 2–7).

---

## [2026-12-06 — Phase 6] — توحيد المنصة، بوابتي Unity وVisual Studio، استمرارية سير العمل، وتقييم ترقية ComfyUI

### Added & Changed
- **إغلاق دفعة Phase 5 التجريبية دون تنفيذ (`Stage A`):** تحديث `Assets/_Pipeline/pilot_staging/pilot_manifest.json` إلى `DEFERRED_BY_PHASE6` (`deferred=True, executed=False`) مع حفظ الـ 17 مرشحاً كمرجع دون تعديل `knowledge.db` أو الأصول الأصلية.
- **توحيد سجل القدرات وبوابتي Unity وVisual Studio (`tool_capability_registry.py` `v4.0.0` + `control_center.py`):** إضافة `discover_unity_portal()` (Unity `6000.6.10f1`, `58` حزمة, CLI `1.1.0`, `ai-game-developer` MCP, `glTFast`, وعزل `Convai`/`Ultimate Preview` كاختياريين غير مثبتين)، `discover_visualstudio_portal()` (VS 2026 `18.12`, MSBuild `18.12.3`, `.NET SDK 11.0.100`, MSVC `14.52`, WinSDK `10.0.26100.0`, `UnityAssetLab.slnx`, VS MCP `3001`)، `resolve_capability()` ببدائل صريحة، ونقاط `/api/unity-portal` و`/api/vs-portal` و`/api/capabilities`.
- **استمرارية سير العمل والتأجيل السلس (`reprocess_queue_worker.py`):** دعم حالات التأجيل غير الحاجزة (`deferred`, `unsupported_format`, `optional_tool_unavailable`, `not_economically_viable`, `needs_manual_review`) لمنع تكرار الفشل اللانهائي أو تعطيل الأصول المستقلة الأخرى، دون تعليم أي مهمة مؤجلة كمكتملة.
- **حفظ نسخة التراجع وتقييم ترقية ComfyUI (`Stage E`):** حفظ `AutonomousPipeline/logs/comfyui_venv_rollback_freeze.txt` (`192` حزمة)، توثيق أن تعريف NVIDIA `610.88` يدعم CUDA `13.3` مسبقاً (لا حاجة لترقية تعريف)، وتوثيق قيد إعادة بناء `custom_rasterizer_kernel.cp311-win_amd64.pyd` قبل إنشاء بيئة `.venv_cu130` معزولة.
- **اختبارات المرحلة 6 (`tests/test_phase6_portals_and_continuity.py`):** `6/6 OK` (`52/52 OK` عبر المراحل 2–6).

---

## [2026-12-06 — Phase 5 (Stages A–D)] — التحقق الحي من الرؤية المحلية وتحضير الدفعة التجريبية المعزولة (`Awaiting Approval`)

### Added & Verified
- **عميل الفحص البصري المحمي (`AutonomousPipeline/tools/vision_qa_client.py`):** تنفيذ عقد JSON صارم من 9 حقول (`VISUAL_QA_SCHEMA_KEYS`) عبر Ollama `/api/chat` (`think=False, format='json'`) مع حماية `gpu_guard` وتفريغ فوري `keep_alive=0`. تم التحقق الحي المتسلسل على صورة تركيبية مع `qwen35-08b-vision:latest` (`4.25s`, `+2.14 GB VRAM`, تفريغ كامل إلى `3,637 MiB`, `SCHEMA_VALID=True`) ثم استعادة ComfyUI `8188` (`26 Hy3D nodes`) بأمان.
- **تصنيف حالة المصدر وبيان الدفعة التجريبية (`legacy_requalification.py` → `Assets/_Pipeline/pilot_staging/pilot_manifest.json`):** تمييز `source_exists_unsupported_format` (`.max`) و`source_exists_requires_conversion` (`.fbx`/`.dae`) و`source_exists_deliverable_naming_mismatch`، تصحيح `Cardassian Battleship` إلى `vehicle` وإضافة `beast.blend` (`creature`) واستبدال حزمة XPS المصنفة خطأ كـ 2D (`17` مرشحاً معزولاً، `executed=False` بانتظار موافقة المستخدم).
- **اختبارات المرحلة 5 (`AutonomousPipeline/tests/test_phase5_vision_and_pilot_prep.py`):** `4/4 OK` (`10/10` مع اختبارات المرحلة 4).

---

## [2026-12-06 — Phase 4] — معايرة الجودة على أصول حقيقية، جاهزية أدوات 3D والرؤية، ومعمارية إعادة التأهيل (`Phase 4 Calibration & Legacy Recovery Prep`)

### Added
- **معمارية إعادة تأهيل الأصول القديمة ومقترح الدفعة التجريبية (`AutonomousPipeline/tools/legacy_requalification.py`):** تقييم قراءة فقط يحفظ التاريخ (`previous_classification` + `decision_delta`)، أولويات مفسّرة (`P1_CRITICAL`–`P4_LOW`)، مسارات إصلاح مرتبطة بالأدوات المتحققة (`REPAIR_ROUTES`)، وتوليد مقترح تجريبي غير منفّذ لـ `16` أصلاً حقيقياً عبر جميع الفئات الـ 13.
- **اختبارات المرحلة 4 (`AutonomousPipeline/tests/test_phase4_calibration_and_requalification.py`):** `6/6 OK` لتغطية إصلاحات التصنيف، توافق الإصدارين `v3.0.0`/`v3.1.0`، اكتشاف `manifests-v2` لـ Ollama، وحفظ الأقفال والتاريخ.

### Fixed & Calibrated (`v3.1.0`)
- **معايرة `quality_framework.py` (`v3.0.0 → v3.1.0` مع حفظ قابلية إعادة إنتاج `v3.0.0`):** إصلاح انحياز تصنيف `creature` (`1,225 → 68`) و`character_humanoid` (`76 → 1,163`) و`static_3d_prop` (`0 → 103`) ومطابقة الكلمة الكاملة لـ `ui_sprite`؛ دعم مجلدات `2D_ASSET` و`ANIMATION`؛ منع القبول الصامت لـ GLB غير المكسو (`NEEDS_REVIEW`)؛ ومعالجة `.blend` كـ `NEEDS_REVIEW` بدلاً من خطأ `zero material slots`.
- **تحديث `tool_capability_registry.py` (`v3.1.0`):** دعم مسار `C:\Users\mrfad\.ollama\models\manifests-v2\ollama.com\library` لاكتشاف جميع النماذج الـ 17 المحلية (`46.63 GB` تشمل `qwen35-08b-vision:latest` و5 نماذج رؤية أخرى) مع إبقاء الرؤية معطلة بأمان ما دام المنفذ `11434` متوقفاً.

---

## [2026-12-06 — Phase 3] — إطار جودة الأصول الاحترافية وخط الإنتاج المنضبط (`Phase 3 Quality Framework & Production Pipeline`)

### Added
- **إطار جودة الأصول الاحترافية (`AutonomousPipeline/tools/quality_framework.py`, `v3.0.0`):** 13 ملف قبول فئوي (`QUALITY_PROFILES`) تفصل بين وجود الملف واكتمال المعالجة وقبول الجودة (`ready` / `rejected` / `needs_manual_review` / `legacy_unverified` / `manual_user_locked`)، مع أوزان وفحوصات حتمية (`PASS`/`FAIL`/`ERROR`/`NEEDS_REVIEW`/`NOT_APPLICABLE`)، منع تجاوز الفشل الحرج برأي الرؤية، وإثباتات بصمات SHA-256 في جدول `asset_quality_validations` الإضافي.
- **سجل قدرات الأدوات والنماذج (`AutonomousPipeline/tools/tool_capability_registry.py`):** جرد قراءة فقط يميّز بين `verified` و`installed_unverified` و`missing` (`Game Asset Optimizer`, `Extra Curve Objects`, `Mio3 UV`, وaddon `Unity Rig`) ويوثّق متطلبات VRAM دون إطلاق أي عبء GPU.
- **خط الإنتاج المنضبط (`AutonomousPipeline/tools/production_pipeline.py`):** 7 عائلات سير عمل محددة المواصفات ومحمية بقفل `gpu_guard` و`POST /free` (لـ ComfyUI فقط) ومتصلة مباشرة ببوابة `evaluate_asset_quality()`، مع فصل المخرجات عن المصادر الأصلية.
- **اختبارات القبول التركيبية الشاملة (`AutonomousPipeline/tests/test_phase3_quality_and_pipeline.py`):** `9/9` اختبارات E2E تركيبية تغطي الخصائص السليمة، غياب الخامات، العظام القديمة 17-bone، حزم PBR، التلف، فشل المعالجة، أخطاء المدقق، الشك البصري، `manual_user_locked=1`، `legacy_unverified`، وتكامل الطابور.

### Changed
- **تكامل بوابة الجودة في `reprocess_queue_worker.py`:** إضافة معامل اختياري `quality_validator_fn` يمنع إغلاق أي مرحلة كـ `completed` عند رفض الجودة أو يوجّهها إلى `needs_manual_review` مع حجب المراحل اللاحقة.
- **ظهور المرحلة 3 في `control_center.py` (`8787`):** إضافة `GET /api/phase3-status` و`phase3_summary` في `/api/status` بشكل قراءة فقط (`?mode=ro`).

---

## [2026-12-06 — Phase 2.1] — التصحيح الجراحي وإغلاق بوابة القبول النهائية (`Phase 2.1 Final Surgical Patch`)

### Fixed & Added
- **In-flight Singleflight في `hybrid_gateway.py` (`8788`):** دمج الطلبات المتطابقة المتزامنة عبر `_inflight` + `threading.Event` دون حجز القفل العام أثناء الشبكة، مع تنظيف مضمون في `finally` وفصل `configured` عن `reachable` (فحص TCP محدد المهلة لـ Ollama `11434`) وإعادة تشغيل الخدمة الحية (`PID 33632`).
- **حماية CLI المستقل بدون Deadlock (`gpu_guard.py`, `comfyui_hunyuan_paint.py`, `run_3d_team.py`):** دعم إعادة الدخول داخل نفس العملية (`_LOCAL_OWNED_LOCKS`)، تغليف `submit_paint_job` (`uses_comfyui=True`) و`run_blender_factory_worker` (`uses_comfyui=False` + `register_child(proc.pid)`) و`run_3d_team.py :: main()` بقفل `gpu_guard`.
- **تكامل بدء التشغيل لـ `txtai_search_service.py` (`8789`):** إضافة `ensure_txtai_search_service()` في `start_all_services.py` بشكل idempotent وCPU-only (`CUDA_VISIBLE_DEVICES=""`).
- **اختبارات القبول النهائية (`tests/test_phase2_acceptance_gate.py`):** `18/18 OK` (`27/27` مع اختبارات المرحلة 2، `3/3` `test_hybrid_gateway`).

---

## [2026-12-06 — Phase 2] — التوجيه الموحد للذكاء الاصطناعي والتحكم بالتنفيذ (`Phase 2 Unified AI Routing & Execution Control`)

### Added
- **معالج طابور إعادة المعالجة الآمن (`AutonomousPipeline/tools/reprocess_queue_worker.py`):** تنفيذ متسلسل وآمن لـ `reprocess_queue` يفرض ترتيب المراحل الإلزامي عبر `legacy_audit.order_asset_actions()` (`1. Rig → 2. Topology/UV → 3. Materials/Hunyuan Paint → 4. Preview/QA`)، مع stage-gating يمنع تشغيل مرحلة لاحقة قبل نجاح السابقة، قفل مستقل لكل `asset_id`، استعادة المهام المنقطعة (`recover_interrupted_jobs`)، محاولات محدودة (`max_retries`) مسجلة في `reprocess_queue_runs` دون اعتبار أي فشل مكتملاً، وحماية `manual_user_locked=1`.
- **خدمة البحث الدلالي المقيمة (`AutonomousPipeline/tools/txtai_search_service.py`, port `8789`):** خادم HTTP مقيم في الذاكرة على CPU فقط (`CUDA_VISIBLE_DEVICES=""`) بدون أي استهلاك لـ VRAM، خفّض زمن البحث الهجين (`FTS5 + txtai + scene_bm25`) من `>45s` timeout إلى `~170ms` مع fallback فوري عند توقف الخدمة.
- **اختبارات المرحلة 2 (`AutonomousPipeline/tests/test_phase2_routing_and_worker.py`):** 9 اختبارات وحدة شاملة تغطي التوجيه الموحّد، `gpu_guard`، `reprocess_queue_worker`، `semantic_classifier`، و`txtai_search_service` (إجمالي **`46/46 OK`**).

### Changed
- **توحيد بوابة الذكاء الاصطناعي (`AutonomousPipeline/hybrid_gateway.py`):** دمج تحميل مفاتيح `ai_router.load_hermes_env_keys()`، إضافة failover تلقائي عبر المزودين، circuit breaker لكل مزود، مهلة ومحاولات مضبوطة، ذاكرة إزالة التكرار (`dedup cache`)، ونقطة `POST /v1/route` + `route_unified_ai()` مع الحفاظ الكامل على التوافق الخلفي.
- **تشديد حارس الـ GPU (`AutonomousPipeline/tools/gpu_guard.py` + `control_center.py`):** تتبع العمليات الفرعية (`register_child(pid)`) وإنهاء الأيتام ومنع تحرير `Assets/_Pipeline/gpu.lock` إذا بقيت عملية GPU فرعية حية مع تعليم الحالة `gpu_unhealthy.json`، وحصر `POST /free` بمهام ComfyUI فقط.
- **تحديث المصنّف الدلالي (`AutonomousPipeline/tools/semantic_classifier.py`):** تخزين النماذج في ذاكرة العملية (`_MODEL_CACHE`) + `unload_models()`، حماية `gpu_job()`، بديل عبر البوابة الموحدة `8788` ثم بديل حتمي، وكتابات حصرية عبر `studio_core.get_db_connection()`.
- **تسجيل خدمات المرحلة 2 في `control_center.py` (`8787`):** إضافة `txtai_search_service` (`8789`) في `SERVICES` ومسار `reprocess_worker` في `DISPATCH_JOBS` و`_GPU_TRACKS`.

---

## [2026-12-05 — Phase 1] — استعادة الثقة في المكتبة، التدقيق الهيكلي، وتوحيد البحث (`Phase 1 Controlled Upgrade`)

### Added
- **محرك التدقيق التراثي الهيكلي (`AutonomousPipeline/tools/legacy_audit.py`):** تدقيق جميع `3,131` أصلاً بدون GPU (فحص GLB ثنائي، التوبولوجي، الخامات، العظام الـ 17، المخرجات، والتصنيف) مع جداول `asset_audit` و`asset_audit_history` و`reprocess_queue` عبر `studio_core.get_db_connection()` وبمعاملة واحدة مع `ROLLBACK`.
- **حارس الـ GPU الموحّد (`AutonomousPipeline/tools/gpu_guard.py`):** يربط كل مهام الـ GPU بقفل واحد فقط `Assets/_Pipeline/gpu.lock` عبر `studio_core.acquire_lock/release_lock` مع `POST /free` لـ ComfyUI وعلامة `gpu_unhealthy.json`.
- **البحث الموحّد (`Assets/_Pipeline/unified_search.py` + `GET /api/search`):** يدمج `FTS5` + `txtai` + `smart_scene_finder (BM25 + RRF)` عبر `rrf_fuse()` مع fallback تلقائي والحفاظ الكامل على `/api/search-semantic` و`/api/search-fts5` و`/api/similar-visual`.
- **اختبارات المرحلة 1 (`AutonomousPipeline/tests/test_phase1_audit_and_search.py`):** 14 اختبار وحدة معزول بقواعد مؤقتة (`34/34 OK` إجمالي).

### Changed
- **دمج أدوات الإنقاذ في `control_center.py` (`8787`):** تسجيل `rescue_corrupt` و`close_non3d` و`legacy_audit` في `DISPATCH_JOBS` و`cmd_map` و`_run_dispatch_worker()` مع نقطة إلغاء `/api/dispatch-cancel/<track>` واعتماد `gpu_guard`.
- **تشديد `rescue_corrupt_assets.py` و`close_non3d_gaps.py` و`batch_studio_factory.py` و`pbr_tools.py`:** قراءات `?mode=ro`، كتابات حصرية عبر `studio_core.get_db_connection()` مع `ROLLBACK`، دعم `--dry-run`، وأدلة فئوية حقيقية قبل الترقية.
- **تحديث `layer3_build_studio_gallery.py`:** توجيه بحث المعرض عبر نقطة الدخول الموحدة `GET /api/search`.

---

## [2026-12-05] — توحيد التوثيق، تفعيل `Hunyuan3D-2.1 Paint`، وإصلاح مصنع 3D

### Added
- **`SYSTEM_TOOLS_INDEX.md`:** خريطة هندسية شاملة للأدوات النشطة (تنفيذية، فهرسة، معاينة، مراقبة) مع مسار التدفق وشبكة الاستدعاءات ونقاط التهيئة.
- **توحيد التوثيق (49 ← 7 ملفات معتمدة):** دمج المراجع المشتتة في `docs/ARCHITECTURE_AND_GOVERNANCE.md` و`docs/ROADMAP_AND_TEMPLATES.md` وأرشفة الملفات القديمة في `docs/_archive_docs/`.
- **منظومة الأدوات المدمجة (`G:\Games-dev\Tools\`):**
  - `ComfyUI` (`PyTorch 2.7.1+cu128`, `--lowvram`, port `8188`) + `ComfyUI-Hunyuan3d-2-1` (21 عقدة + `custom_rasterizer` + `mesh_inpaint_processor` + أوزان `tencent/Hunyuan3D-2.1` و`facebook/dinov2-giant`) + `ComfyUI-MVAdapter`.
  - `Game-Asset-Manager (GAM v1.4.6)`، `xatlas 0.0.11`، `StableGen` / `Mat-Baker` / `open_painter` (إضافات Blender 5.3)، ونسخ `AutoRemesher` / `UniRig` / `material-maker` / `AutoTPose` / `stable-fast-3d`.
- **أدوات `AutonomousPipeline/tools/` الجديدة:** `semantic_classifier.py` (`SigLIP 2` + `CLAP`)، `txtai_search_engine.py` (`FAISS`)، `comfyui_hunyuan_paint.py` (`--paint` + `--free-vram`)، `mesh_optimizer.py` (`xatlas`)، `batch_studio_factory.py`، `rescue_corrupt_assets.py`، و`close_non3d_gaps.py`.
- **تكامل Unity 6:** إضافة `com.unity.cloud.gltfast (6.10.1)` + `com.ivanmurzak.unity.mcp (0.19.1)` + `UnityAssetLab/Assets/Editor/StudioAutoPrefabImporter.cs`.
- **اختبارات التكامل:** `AutonomousPipeline/tests/test_studio_e2e_integration.py` (إجمالي `20/20` اختبار).

### Changed
- **إعادة تصميم المعرض (`8765`) ولوحة التحكم (`8787`):** واجهة Obsidian Glass v5 مع نقاط API جديدة (`/api/hunyuan-paint`, `/api/remesh-uv`, `/api/open-tool`, `/api/corrupt-audit`, `/api/export-unity`, `/api/reclassify`, `/api/search-semantic`).
- **ترقية عارض 3D في `GALLERY.html`:** استخدام `<model-viewer>` لملفات `.glb/.gltf` (لدعم `EXT_texture_webp` وPBR) مع إبقاء `Online3DViewer` لملفات `.obj/.fbx`.
- **إصلاح جذري لمصنع `blender_factory_worker.py`:** استعادة الخامات الأصلية عبر `find_missing_files` + الحفاظ التام على الخامات المدمجة الصالحة + خامة مانيكان نظيفة لحزم الحركات + منع ربط `Alpha` العشوائي + مولّد عظام بشري 17 عظمة (`StudioHumanoidRig`) للشخصيات غير المربوطة.

### Fixed
- إصلاح خطأ `Unsupported extension: EXT_texture_webp` في معاينة 3D.
- إصلاح توافق `trust_remote_code=True` و`VAE slicing/tiling` في `ComfyUI-Hunyuan3d-2-1/hy3dpaint/utils/multiview_utils.py`.
- إصلاح تصدير ملفات `.flac / .tga / .webp` في `/api/export-unity`.
- إنقاذ وإعادة تصنيف `114` أصلاً غير 3D من `corrupt_3d_audit.json` وترقية `164` أصلاً غير 3D، لتصل جاهزية المكتبة إلى `Ready5 = 3,014 / 3,131 (96.3%)`.

---

## [2026-12-03] — معمارية `AutonomousPipeline` وبوابة القبول (`Compliance Gate`)

### Added
- `AutonomousPipeline/` مع بيئة Python 3.11 `.venv` (`google-antigravity 0.1.24`, `protobuf 7.36.2`).
- `supervisor.py`, `control_center.py` (`8787`), `hybrid_gateway.py` (`8788`), `run_3d_team.py`, `start_all_services.py`, `START_STUDIO_ALL.bat`.
- `compliance_gate.py`, `arch_audit.py`, `Assets/_Pipeline/qa_contracts.py`, والرسوم التفاعلية `ARCHITECTURE_VISUAL.html` و`PROJECT_ARCHITECTURE_EXPLAINER.html`.

### Fixed & Archived
- إزالة الاستيراد الدائري بين `studio_image_agent.py` و`studio_vision_curator.py` عبر `qa_contracts.py`.
- فك ارتباط `studio_tools.py` عن `autonomous_studio_daemon.py` وعزل 3 سكربتات غير ممتثلة في `_quarantine_noncompliant/`.
- أرشفة 6 ملفات وهمية (`new_ingestion.py`, `write_*.py`...) وملف مكرر في `_archive_legacy/cleanup_20261203/`.

---

## [2026-11-30 — 2026-12-01] — خط الاستقبال الموحد (`Priority 4`) وتوجيه الذكاء الهجين

### Added
- `ingestion_classifier.py` (مع `PromptGuardLayer` واختبارات الوحدة)، `ai_router.py`، `studio_ai_cache.py`، `perceptual_dedup.py`، `undo_ledger.py`، و`watchdog_inbox.py`.
- أرشفة السكربتات الانتقالية القديمة إلى `Assets/_Pipeline/_archive_legacy/`.

---

## [2026-12-11] — Unified Platform Milestone: External Asset Catalogs + Subagent Expansion

### Added
- `AutonomousPipeline/vendor/assethub/` — FFloriani/assethub MCP server (MIT, Node.js, 9 sites).
- `AutonomousPipeline/vendor/cc0-asset-index/` — CC0 Asset Index (CC0, Python CLI, ~2,500 assets).
- `AutonomousPipeline/tools/external_asset_catalog.py` — Unified search facade.
- `AutonomousPipeline/tests/test_external_asset_catalog.py`, `test_external_subagents.py` — Tests.
- `AutonomousPipeline/skills/external/` — awesome-gamedev-agent-skills + openaigamesdesigner skill packs.
- `docs/memory/subagents/` — 9 new subagent memory logs (asset_catalog_researcher, game_design_lead, game_audio_designer, game_animation_technical_artist, gameplay_qa_engineer, procedural_world_designer, unity_engine_integrator, godot_engine_integrator, unreal_engine_integrator).
- `AutonomousPipeline/tools/arch_audit.py` — Added `skills`/`vendor` to IGNORED_DIRS (fix import cycle).

### Changed
- `AutonomousPipeline/config.json` — Registered `assethub` MCP server + `cc0_asset_index` CLI tool.
- `AutonomousPipeline/agents/subagents.py` — 12+ core subagents (was 4).
- `INTEGRATION_STATUS.md` — AssetHub + CC0 status updated to WIRED.

### Fixed
- `test_arch_audit` import cycle (anim_pipeline ↔ pipeline_v2) — resolved by ignoring skills/vendor dirs.
- `test_compliance_gate` — created missing 9 subagent memory logs.

### Verified
- `supervisor.py --once --no-llm` → status=OK, exit 0.
- `unittest discover` → 405 tests, 0 failures, 2 errors (environmental), 1 skipped.
- Tag: `unified-20261211` on main.
