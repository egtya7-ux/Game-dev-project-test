# SYSTEM_TOOLS_INDEX.md — الخريطة الهندسية لأدوات نظام Games-dev

مرجع تقني موحد للأدوات الفعلية في `G:\Games-dev` مبني حصراً على الكود المصدري الحالي (دون افتراضات).

---

## 1. مسار التدفق العام (Execution Flow)

```text
START_STUDIO_ALL.bat
  └─► AutonomousPipeline/start_all_services.py :: main() [L74]
        ├─► [Gate] compliance_gate.py :: audit_all_agents_and_quarantine() [L40]
        ├─► control_center.py (HTTP 127.0.0.1:8787)          ← لوحة التحكم والتشغيل الدفعي + GPU Lock
        ├─► hybrid_gateway.py (HTTP 127.0.0.1:8788)          ← بوابة توجيه LLM الهجين (Ollama / Cloud)
        ├─► studio_gallery_server.py (HTTP 127.0.0.1:8765)   ← خادم المعرض + واجهات API التفاعلية
        ├─► watchdog_inbox.py                                 ← مراقبة 00_Inbox_Downloads تلقائياً
        └─► supervisor.py --daemon                           ← دورة الإشراف الدورية (كل 600s)

[مسار البيانات الرئيسي للأصول]
00_Inbox_Downloads
  ──► watchdog_inbox.py ──► process_inbox_downloads.py + ingestion_classifier.py + perceptual_dedup.py
  ──► knowledge.db (SQLite WAL)
        ├─► [معالجة 3D] run_3d_team.py / batch_studio_factory.py
        │     ├──► pbr_tools.py (تخطيط الخامات + Vision QA عبر المزود المحدد Ollama/LocalAI من خلال Gateway)
        │     ├──► blender_factory_worker.py (Blender 5.3: حفظ الخامات + عظام + GLB + PNG 1024×768)
        │     └──► comfyui_hunyuan_paint.py ──► ComfyUI (8188 / Hy3D21* 360° PBR Paint)
        ├─► [تحسين 3D] mesh_optimizer.py (xatlas UV + trimesh decimation)
        ├─► [فهرسة وبحث] semantic_classifier.py (SigLIP 2 + CLAP) ──► txtai_search_engine.py (FAISS)
        ├─► [عرض وبناء] layer3_build_studio_gallery.py ──► Assets/GALLERY.html ◄── studio_gallery_server.py (8765)
        └─► [تصدير Unity] POST /api/export-unity ──► UnityAssetLab/Assets/StudioImport/
              └──► StudioAutoPrefabImporter.cs (glTFast 6.10.1 ──► Assets/StudioPrefabs/)
```

---

## 2. تصنيف وتفاصيل الأدوات (Tool Inventory)

### 2.1 الأدوات التنفيذية (Execution Tools)

| الأداة والمسار | الدالة الرئيسية (سطر) | المصدر | آلية العمل والمدخلات / المخرجات | شبكة الارتباط (Upstream ◄ / ► Downstream) |
| :--- | :--- | :--- | :--- | :--- |
| **`start_all_services.py`**<br>`AutonomousPipeline/start_all_services.py` | `main()` (`L74`), `_spawn_silent()` (`L62`) | أساسي (`AutonomousPipeline`) | يفحص بوابة الامتثال ثم يشغّل صامتاً (`CREATE_NO_WINDOW`) خوادم `8787` و`8788` و`8765` و`watchdog_inbox` و`supervisor --daemon`. يكتب في `logs/boot_launcher.log`. | **Upstream:** `compliance_gate.py`.<br>**Downstream:** يستدعيه `START_STUDIO_ALL.bat`. |
| **`supervisor.py`**<br>`AutonomousPipeline/supervisor.py` | `run_supervisor_cycle()` (`L167`), `build_supervisor_agent()` (`L124`) | أساسي (`google-antigravity 0.1.24`) | يدير دورة صيانة الاستوديو (`--once` أو `--daemon` كل 600s) مع قفل PID (`logs/supervisor.lock`) ويكتب `supervisor_status.json` و`supervisor_audit.jsonl`. | **Upstream:** `config.json`, `compliance_gate.py`, `subagents.py`, `studio_tools.py`.<br>**Downstream:** `start_all_services.py`, `control_center.py`. |
| **`run_3d_team.py`**<br>`AutonomousPipeline/run_3d_team.py` | `run_blender_factory_worker()` (`L460`), `run_batch()` (`L533`), `build_3d_factory_agent()` (`L292`) | أساسي + `blenderwright` MCP | ينسق معالجة أصول 3D: يخطط الخامات، يستدعي `blender_factory_worker.py`، يفحص المخرج بـ `qwen35-08b-vision`، ويثبت النتيجة في `knowledge.db`. يُسجل رفض Vision QA كفشل أصل وحالة دفعة `PARTIAL` حتى عند نجاح حفظ الرفض. | **Upstream:** `config.json`, `pbr_tools.py`, `blender_factory_worker.py`, `compliance_gate.py`, `subagents.py`.<br>**Downstream:** `control_center.py`, `batch_studio_factory.py`. |
| **`batch_studio_factory.py`**<br>`AutonomousPipeline/tools/batch_studio_factory.py` | `_process_3d_asset()` (`L87`), `run_mode_defects()` (`L182`), `run_mode_near4()` (`L212`), `run_mode_unify5()` (`L255`), `run_mode_repair_all()` (`L279`), `run_mode_triage_low()` (`L400`) | أساسي (مضاف حديثاً) | مشغّل دفعي للأصول ثلاثية الأبعاد (عيوب، Near4، توحيد 5/5، إصلاح كامل + عظام، فرز ≤3/5). يخرج تحديثات DB + `corrupt_3d_audit.json` + `needs_hunyuan_paint_queue.json` + `low_score_triage_report.json`. | **Upstream:** `run_3d_team.py`, `pbr_tools.py`, `knowledge.db`.<br>**Downstream:** `control_center.py` (`studio_factory_defects`, `studio_factory_unify5`). |
| **`blender_factory_worker.py`**<br>`AutonomousPipeline/tools/blender_factory_worker.py` | `main()` (`L790`), `_apply_materials()` (`L515`), `_auto_rig_humanoid_if_needed()` (`L465`), `_setup_studio_and_render()` (`L650`) | أساسي (`Blender 5.3` headless) | يستقبل `job.json`، يستورد المجسم، يشغّل `find_missing_files`، يحافظ على الخامات الأصلية الصالحة، يضيف عظاماً بشرية 17-bone للشخصيات غير المربوطة، يصدّر `_game_ready.glb` (`2K WebP`)، ويصوّر PNG `1024×768 AgX`. | **Upstream:** `Blender 5.3` (`bpy`), ملف `job.json` من `run_3d_team.py`.<br>**Downstream:** `run_3d_team.py` (عبر `subprocess`). |
| **`pbr_tools.py`**<br>`AutonomousPipeline/tools/pbr_tools.py` | `inspect_asset_and_plan_materials()` (`L296`), `inspect_render_with_vision_model()` (`L605`), `commit_3d_asset_result()` (`L674`) | أساسي + `Ollama` + `Hybrid Gateway` (Vision QA) | يفحص مجلد الأصل ويصنّف قنوات PBR، ويستشير `ministral-8b-16k` عبر Ollama إذا كان `models.supervisor_provider` أو بادئة النموذج يحدد `ollama`، مع استمرار دعم النموذج غير المؤهل في الإعدادات القديمة؛ إذا اختير مزود آخر أو تعارضت البادئة، يستخدم المطابقة الحتمية بدلاً من إرسال الطلب إلى Ollama. يفحص صور الرندر بـ `qwen35-08b-vision` (`format=json, think=False`) عبر مزود Vision QA المحدد (Ollama أو LocalAI) من خلال Gateway، ويكتب النتائج في `knowledge.db`. | **Upstream:** `knowledge.db`, `Ollama (11434)`, `Hybrid Gateway (8788)`, `layer3_build_studio_gallery.py`.<br>**Downstream:** `run_3d_team.py`, `batch_studio_factory.py`, `subagents.py`. |
| **`comfyui_hunyuan_paint.py`**<br>`AutonomousPipeline/tools/comfyui_hunyuan_paint.py` | `submit_paint_job()` (`L162`), `build_paint_prompt()` (`L91`), `free_comfyui_vram()` (`L75`), `check_comfyui_hunyuan()` (`L30`) | مدمج حديثاً (`ComfyUI` + `ComfyUI-Hunyuan3d-2-1`) | ينسخ المجسم والصورة المرجعية إلى `ComfyUI/input`، يرسل رسم العقد (`Hy3D21*`) إلى `http://127.0.0.1:8188/prompt`، ينتظر مخرج `.glb` المكسو بـ 6 زوايا PBR، ويفرغ VRAM عبر `POST /free`. | **Upstream:** `ComfyUI (8188)`, `tencent/Hunyuan3D-2.1`, `facebook/dinov2-giant`.<br>**Downstream:** `studio_gallery_server.py` (`POST /api/hunyuan-paint`). |
| **`mesh_optimizer.py`**<br>`AutonomousPipeline/tools/mesh_optimizer.py` | `optimize_mesh_xatlas()` (`L56`), `check_tools()` (`L32`) | مدمج حديثاً (`jpcy/xatlas` + `trimesh`) | يقرأ `.glb/.obj`، يقلل المضلعات اختيارياً (`max_faces`)، يعيد فرد الـ UV بـ `xatlas.parametrize`، ويصدّر `*_xatlas_opt.glb`. | **Upstream:** `ComfyUI\.venv` (`xatlas`, `trimesh`, `numpy`).<br>**Downstream:** `studio_gallery_server.py` (`POST /api/remesh-uv`). |
| **`rescue_corrupt_assets.py`**<br>`AutonomousPipeline/tools/rescue_corrupt_assets.py` | `main()` (`L57`) | أساسي (مضاف حديثاً) | يفحص `corrupt_3d_audit.json`، يعيد تصنيف الملفات غير الـ 3D لمسارها الحقيقي (`AUDIO`/`2D_ASSET`/`PACKAGE_TOOL`) ويحوّل ملفات `OBJ` القابلة للإنقاذ إلى `*_rescued.glb`. | **Upstream:** `corrupt_3d_audit.json`, `knowledge.db`, `trimesh`.<br>**Downstream:** **غير مستدعى برمجياً (Standalone CLI)**. |
| **`close_non3d_gaps.py`**<br>`AutonomousPipeline/tools/close_non3d_gaps.py` | `main()` (`L43`) | أساسي (مضاف حديثاً) | يمسح أصول `AUDIO`/`2D_ASSET`/`PBR_TEXTURE`/`PACKAGE_TOOL`/`ANIMATION` ذات `score < 5`، يكتشف عيناتها/معايناتها على القرص ويرقّي الصالح منها إلى `5/5 QA`. | **Upstream:** `knowledge.db`, `G:\Games-dev\Assets`.<br>**Downstream:** **غير مستدعى برمجياً (Standalone CLI)**. |
| **`process_inbox_downloads.py`**<br>`Assets/_Pipeline/process_inbox_downloads.py` | `main()` (`L137`), `extract_small_archives()` (`L109`) | أساسي (`_Pipeline`) | يعالج الملفات الواردة في `00_Inbox_Downloads`: فك الضغط، فحص التكرار (`perceptual_dedup`)، استخراج بيانات AI (`extract_aimetadata`)، التصنيف (`ingestion_classifier`)، والنقل مع تسجيل `undo_ledger`. | **Upstream:** `studio_core.py`, `ai_router.py`, `ingestion_classifier.py`, `perceptual_dedup.py`, `extract_aimetadata.py`, `undo_ledger.py`.<br>**Downstream:** `watchdog_inbox.py`, `master_pipeline.py`, `integrations/unified_ai.py`. |
| **`strict_original_relink.py`**<br>`Assets/_Pipeline/strict_original_relink.py` | `main()` (`L616`), `scan_relink_candidates()` (`L160`) | أساسي (`_Pipeline`) | يعيد ربط الخامات الأصلية لمجلدات 3D عبر `_blender_lookdev_worker_v2.py` ويحدث صور المعاينة. يحافظ على تحديثات الأصول الناجحة، ويعيد ملخص النتائج الجزئية (`passed`/`failed`)، ويسجل `job_partial`، ويعيد رمز خروج غير صفري. | **Upstream:** `studio_image_agent.py`, `_blender_lookdev_worker_v2.py`, `master_studio_thumbnail_factory.py`, `layer3_build_studio_gallery.py`.<br>**Downstream:** `control_center.py` (مسار `relink`). |
| **`batch_certify_5of5_qa.py`**<br>`Assets/_Pipeline/batch_certify_5of5_qa.py` | `main()` (`L141`), `run_chunk()` (`L117`) | أساسي (`_Pipeline`) | يشغّل `_blender_qa_5of5_worker_v2.py` للتحقق الهندسي من أصول 3D واعتمادها (`qa_verified=1`). | **Upstream:** `_blender_qa_5of5_worker_v2.py`, `layer3_build_studio_gallery.py`.<br>**Downstream:** `control_center.py` (مسار `visual_qa`). |
| **`StudioAutoPrefabImporter.cs`**<br>`UnityAssetLab/Assets/Editor/StudioAutoPrefabImporter.cs` | `OnPostprocessAllAssets()` (`L17`), `RebuildAllStudioPrefabs()` (`L37`) | مدمج حديثاً (`Unity glTFast` + `Unity-MCP`) | يراقب مجلد `Assets/StudioImport/` داخل Unity، وبمجرد وصول أي `.glb/.gltf/.fbx/.obj` يبني منه تلقائياً `.prefab` داخل `Assets/StudioPrefabs/`. | **Upstream:** `com.unity.cloud.gltfast (6.10.1)`, `studio_gallery_server.py` (`POST /api/export-unity`).<br>**Downstream:** Unity Editor AssetPostprocessor. |
| **`master_pipeline.py`** / **`studio_auto_organizer.py`** / **`organize_cmu_and_mixamo.py`** / **`character_rig_triage.py`** | `MasterPipeline` (`L94`) / `route_inbox_items()` (`L146`) / `organize_cmu()` (`L159`) / `run_triage()` (`L77`) | أساسي (`_Pipeline`) | سكربتات تشغيل وتنظيم مساعدة للمسارات القديمة والمحلية. | **Downstream:** **غير مستدعاة تلقائياً حالياً (Standalone CLI / عند الطلب فقط)** (عدا `master_pipeline.py` المدرج في `allowed_legacy_scripts`). |

---

### 2.2 أدوات الفهرسة والبحث والتصنيف (Indexing & Classification Tools)

| الأداة والمسار | الدالة الرئيسية (سطر) | المصدر | آلية العمل والمدخلات / المخرجات | شبكة الارتباط (Upstream ◄ / ► Downstream) |
| :--- | :--- | :--- | :--- | :--- |
| **`semantic_classifier.py`**<br>`AutonomousPipeline/tools/semantic_classifier.py` | `classify_image_siglip2()` (`L63`), `classify_audio_clap()` (`L103`), `batch_retag_3d_siglip2()` (`L148`), `batch_retag_audio_clap()` (`L211`), `fix_asset_tags_in_db()` (`L124`) | مدمج حديثاً (`SigLIP 2` + `LAION CLAP`) | يصنّف صور 3D بـ `google/siglip2-base-patch16-224` والصوتيات بـ `laion/clap-htsat-unfused` (`librosa` 48kHz) على `RTX 5060 CUDA`، ويحدّث `themes_json` و`role` في `knowledge.db`. | **Upstream:** `ComfyUI\.venv` (`torch+cu128`, `transformers`, `librosa`), `knowledge.db`.<br>**Downstream:** `control_center.py` (`siglip2_batch`, `clap_batch`), `studio_gallery_server.py` (`POST /api/reclassify`). |
| **`txtai_search_engine.py`**<br>`AutonomousPipeline/tools/txtai_search_engine.py` | `build_index()` (`L28`), `search_semantic()` (`L69`) | مدمج حديثاً (`neuml/txtai` + `FAISS`) | يبني فهرساً متجهياً متعدد اللغات (`paraphrase-multilingual-MiniLM-L12-v2`) لجميع صفوف `knowledge.db` في `Assets/_Pipeline/txtai_index/` ويجيب عن استعلامات البحث بالمعنى. | **Upstream:** `ComfyUI\.venv` (`txtai`, `faiss-cpu`), `knowledge.db`.<br>**Downstream:** `control_center.py` (`txtai_rebuild`), `txtai_search_service.py`. |
| **`txtai_search_service.py`**<br>`AutonomousPipeline/tools/txtai_search_service.py` | `PersistentTxtaiEngine` (`L40`), `main()` (`L145`) | أساسي (`Phase 2`, `HTTP 127.0.0.1:8789`, CPU-only) | خادم بحث دلالي مقيم في الذاكرة على CPU فقط (`CUDA_VISIBLE_DEVICES=""`) يقضي على زمن الإقلاع (45s ← ~170ms) دون أي تنازع على RTX 5060 VRAM. يخدم `/health` و`/search` و`/reload`. | **Upstream:** `ComfyUI\.venv` (`txtai`), `Assets/_Pipeline/txtai_index/`.<br>**Downstream:** `unified_search.py`, `studio_gallery_server.py` (`/api/search`, `/api/search-semantic`), `control_center.py`. |
| **`reprocess_queue_worker.py`**<br>`AutonomousPipeline/tools/reprocess_queue_worker.py` | `select_next_eligible_tasks()` (`L121`), `process_one_task()` (`L239`), `run_worker_batch()` (`L384`), `recover_interrupted_jobs()` (`L101`) | أساسي (`Phase 2`) | معالج طابور إعادة المعالجة الآمن: يفرض ترتيب المراحل (`Rig → Topology/UV → Materials/Hunyuan Paint → Preview/QA`) عبر `legacy_audit.order_asset_actions()` مع stage-gating وقفل مستقل لكل `asset_id` واستعادة بعد الانقطاع و`gpu_guard`. | **Upstream:** `legacy_audit.py`, `gpu_guard.py`, `studio_core.py`, `knowledge.db`.<br>**Downstream:** `control_center.py` (`reprocess_worker`). |
| **`studio_core.py`**<br>`Assets/_Pipeline/studio_core.py` | `get_db_connection()` (`L39`), `ensure_gate1_schema()` (`L49`), `get_unified_metrics()` (`L79`), `acquire_lock()` (`L175`) | أساسي (`_Pipeline`) | النواة الموحدة للاتصال الآمن بـ `knowledge.db` (WAL + `busy_timeout`) وحساب المقاييس الموحدة وإدارة `gpu.lock`. | **Upstream:** `knowledge.db`, `sqlite3`.<br>**Downstream:** 16 وحدة في `Assets/_Pipeline/` (بما فيها `studio_gallery_server.py` و`layer3_build_studio_gallery.py` و`ai_router.py`). |
| **`ingestion_classifier.py`**<br>`Assets/_Pipeline/ingestion_classifier.py` | `classify_asset_pack()` (`L91`), `validate_classification()` (`L218`) | أساسي (`_Pipeline`) | يصنّف حزم الأصول الجديدة إلى الفئة والمسار (`track`) مع حماية ضد الحقن (`PromptGuardLayer`) وبديل حتمي (`_deterministic_fallback`). | **Upstream:** `ai_router.py`, `studio_core.py`, `ingestion_learnings.py`.<br>**Downstream:** `process_inbox_downloads.py`, `ingest_pbr_mega_library.py`, `expand_xps_packs_to_characters.py`, `integrations/`. |
| **`fileorganizer_tools.py`**<br>`Assets/_Pipeline/integrations/fileorganizer_tools.py` | `search_fts5()`, `run_clip_index()`, `get_watch_status()` | مدمج (`FileOrganizer`) | يدير فهرس البحث النصي السريع (`studio_fts5_search.db`) والبحث البصري (`clip_visual_index.db`). | **Upstream:** `studio_core.py`, `Assets/FileOrganizer`.<br>**Downstream:** `studio_gallery_server.py` (`/api/search-fts5`, `/api/similar-visual`, `/api/library-health`), `studio_image_agent.py`, `studio_vision_curator.py`. |
| **`perceptual_dedup.py`**<br>`Assets/_Pipeline/perceptual_dedup.py` | `compute_hashes()` (`L15`), `PerceptualDedupIndex` (`L47`) | أساسي (`_Pipeline`) | يكتشف الصور والأصول المكررة بصرياً عبر التجزئة الإدراكية (pHash / Hamming distance). | **Upstream:** `PIL`, `imagehash`.<br>**Downstream:** `process_inbox_downloads.py`, `integrations/unified_ai.py`. |
| **`smart_scene_finder.py`**<br>`Assets/_Pipeline/smart_scene_finder.py` | `search_db_hybrid()` (`L192`), `bm25_score_docs()` (`L97`), `rrf_fuse()` (`L129`) | أساسي (`_Pipeline`) | محرك بحث هجين (BM25 + RRF) لاختيار أصول مشهد كامل من `knowledge.db`. | **Upstream:** `ai_router.py`, `knowledge.db`.<br>**Downstream:** **غير مستدعى برمجياً (Standalone CLI)**. |

---

### 2.3 أدوات المعاينة والعرض والواجهات (Preview & UI Tools)

| الأداة والمسار | الدالة الرئيسية (سطر) | المصدر | آلية العمل والمدخلات / المخرجات | شبكة الارتباط (Upstream ◄ / ► Downstream) |
| :--- | :--- | :--- | :--- | :--- |
| **`layer3_build_studio_gallery.py`**<br>`Assets/_Pipeline/layer3_build_studio_gallery.py` | `main()` (`L45`), `path_to_uri()` (`L38`) | أساسي + مدمج (`<model-viewer>` + `Online3DViewer`) | يقرأ `knowledge.db` ويولّد واجهة المعرض الموحدة `Assets/GALLERY.html` (Obsidian Glass v5، بحث FTS5 + `txtai`، نافذة معاينة 360° بـ `<model-viewer>` لـ GLB/WebP و`Online3DViewer` لـ OBJ/FBX، أزرار `SigLIP 2` / `Hunyuan3D-Paint` / `xatlas` / `Unity`). | **Upstream:** `studio_core.py`, `knowledge.db`, `studio_gallery_server.py` (endpoints).<br>**Downstream:** `pbr_tools.py`, `batch_certify_5of5_qa.py`, `strict_original_relink.py`, `master_pipeline.py`. |
| **`studio_gallery_server.py`**<br>`Assets/_Pipeline/studio_gallery_server.py` | `StudioGalleryHandler` (`L44`), `main()` (`L566`) | أساسي (`HTTP 127.0.0.1:8765`) | يخدم `GALLERY.html` والملفات الثابتة (مع `Cache-Control: no-store`) ويوفر 18+ نقطة API: `/api/model-file`, `/api/search-semantic`, `/api/search-fts5`, `/api/similar-visual`, `/api/reclassify`, `/api/hunyuan-paint`, `/api/remesh-uv`, `/api/export-unity`, `/api/corrupt-audit`, `/api/open-tool`, `/api/save-manual-edit`, `/api/flag`. | **Upstream:** `studio_core.py`, `studio_image_agent.py`, `fileorganizer_tools.py`, `comfyui_hunyuan_paint.py`, `mesh_optimizer.py`, `semantic_classifier.py`, `txtai_search_engine.py`.<br>**Downstream:** `start_all_services.py`, `control_center.py`, المتصفح (`GALLERY.html`). |
| **`studio_image_agent.py`**<br>`Assets/_Pipeline/studio_image_agent.py` | `StudioMemoryStore` (`L84`), `apply_manual_image_edit()`, `browse_asset_folder()`, `set_user_flag()` | أساسي (`_Pipeline`) | يدير عمليات صور المعاينة اليدوية (اقتصاص، سطوع، قفل يدوي `manual_user_locked`)، تصفح مجلد الأصل، وفتح المجلد في المستكشف. | **Upstream:** `studio_core.py`, `qa_contracts.py`, `studio_vision_curator.py`, `fileorganizer_tools.py`.<br>**Downstream:** `studio_gallery_server.py`, `strict_original_relink.py`, `master_pipeline.py`. |
| **`master_studio_thumbnail_factory.py`** & **`character_preview_generator.py`** | `write_blender_worker()` (`L139`) / `render_with_f3d()` (`L105`) | أساسي (`_Pipeline` + `F3D`) | مولدات صور معاينة مساعدة لملفات 3D والشخصيات (عبر `_master_blender_thumb_worker.py` أو `F3D`). | **Upstream:** `Blender 5.3` / `F3D`, `layer3_build_studio_gallery.py`.<br>**Downstream:** `master_pipeline.py`, `strict_original_relink.py`. |
| **`Game-Asset-Manager`**<br>`Tools/Game-Asset-Manager/START_GAME_ASSET_MANAGER.bat` | تطبيق Electron + React + Three.js (`v1.4.6`) | مدمج حديثاً (`iam-aydin/Game-Asset-Manager`) | عارض ومدير أصول سطح مكتب اختياري مستقل. | **Upstream:** `Node.js` + `better-sqlite3`.<br>**Downstream:** `studio_gallery_server.py` (`POST /api/open-tool` مع `tool="gam"`). |

---

### 2.4 أدوات المراقبة والحوكمة والتوجيه (Monitoring, Governance & Routing Tools)

| الأداة والمسار | الدالة الرئيسية (سطر) | المصدر | آلية العمل والمدخلات / المخرجات | شبكة الارتباط (Upstream ◄ / ► Downstream) |
| :--- | :--- | :--- | :--- | :--- |
| **`control_center.py`**<br>`AutonomousPipeline/control_center.py` | `get_db_summary()` (`L319`), `get_3d_texturing_stats()` (`L349`), `_run_dispatch_worker()` (`L506`) | أساسي (`HTTP 127.0.0.1:8787`) | لوحة القيادة الموحدة: تعرض حالة 9 خدمات (شاملة `ComfyUI 8188` و`Gateway 8788` و`Gallery 8765` و`Ollama 11434`)، إحصائيات DB (مع ذاكرة تخزين مؤقت 30s)، وتشغّل 11 مساراً دفعياً محمياً بقفل `_GPU_JOB_LOCK`. | **Upstream:** `config.json`, `compliance_gate.py`, `knowledge.db`, جميع السكربتات في `cmd_map`.<br>**Downstream:** `start_all_services.py`, `START_CONTROL_CENTER.bat`, المتصفح (`8787`). |
| **`hybrid_gateway.py`**<br>`AutonomousPipeline/hybrid_gateway.py` | `HybridRouteController` (`L32`), `GatewayHandler` (`L153`), `main()` (`L236`) | أساسي (`HTTP 127.0.0.1:8788`) | بوابة OpenAI-compatible توجّه طلبات الوكلاء بين `Ollama (11434)` والمزودين السحابيين مع circuit breaker وcooldown وسجل توجيه `logs/hybrid_gateway_routes.jsonl`. | **Upstream:** `Ollama (11434)`, `gpu.lock`.<br>**Downstream:** `start_all_services.py`, `control_center.py`, `run_3d_team.py`. |
| **`compliance_gate.py`**<br>`AutonomousPipeline/tools/compliance_gate.py` | `audit_all_agents_and_quarantine()` (`L40`) | أساسي (`AGENTS.md` Gate) | يتحقق من وجود قاعدة `verification-before-completion` الحرفية في كل وكيل نشط ويعزل أي سكربت غير ممتثل في `_quarantine_noncompliant/`. | **Upstream:** `AutonomousPipeline/`, `Assets/_Pipeline/`.<br>**Downstream:** `start_all_services.py`, `supervisor.py`, `control_center.py`, `run_3d_team.py`, `subagents.py`. |
| **`quality_framework.py`**<br>`AutonomousPipeline/tools/quality_framework.py` | `evaluate_asset_quality()`, `record_quality_validation()`, `detect_asset_category()`, `summarize_quality_validations()` | أساسي (`Phase 3`, `v3.0.0`) | إطار قبول الجودة الاحترافية: 13 ملف قبول فئوي (`QUALITY_PROFILES`)، فحوصات حتمية للـ 3D والصور والـ PBR والعظام، فصل الرؤية والمراجعة البشرية، وحفظ الإثباتات في `asset_quality_validations`. | **Upstream:** `legacy_audit.py`, `studio_core.py`, `knowledge.db`.<br>**Downstream:** `production_pipeline.py`, `reprocess_queue_worker.py`, `control_center.py` (`/api/phase3-status`). |
| **`tool_capability_registry.py`**<br>`AutonomousPipeline/tools/tool_capability_registry.py` | `build_capability_registry()`, `discover_unity_portal()`, `discover_visualstudio_portal()`, `resolve_capability()` | أساسي (`Phase 6`, `v4.0.0`) | السجل الموحد للقدرات التطويرية (28 أداة وبوابة): يوحّد جرد Blender/ComfyUI/AI مع بوابة Unity (6 قدرات) وبوابة Visual Studio 2026 (5 قدرات) وتوجيه حتمي ببدائل صريحة دون تشغيل أحمال GPU. | **Upstream:** `UnityAssetLab`, `VS 2026`, `Tools/`, `mcp_config.json`, `8188`/`8788`/`8789`/`7800`/`3001`.<br>**Downstream:** `control_center.py` (`/api/unity-portal`, `/api/vs-portal`, `/api/capabilities`, `/api/phase3-status`). |
| **`production_pipeline.py`**<br>`AutonomousPipeline/tools/production_pipeline.py` | `WORKFLOW_SPECS`, `select_workflow_for_asset()`, `execute_production_workflow()` | أساسي (`Phase 3`, `v3.0.0`) | خطوط الإنتاج الـ 7 المنضبطة (ComfyUI + Blender 5.3) المرتبطة بـ `gpu_guard.py` وبوابة الجودة `quality_framework.py` مع فصل تام للمخرجات عن الأصول الأصلية. | **Upstream:** `quality_framework.py`, `gpu_guard.py`, `comfyui_hunyuan_paint.py`, `run_3d_team.py`.<br>**Downstream:** `control_center.py`, `reprocess_queue_worker.py`. |
| **`legacy_requalification.py`**<br>`AutonomousPipeline/tools/legacy_requalification.py` | `build_requalification_record()`, `compute_requalification_priority()`, `generate_pilot_proposal()`, `prepare_pilot_staging_manifest()`, `classify_source_state()` | أساسي (`Phase 4+5`, قراءة فقط) | معمارية إعادة تأهيل الأصول القديمة وتصنيف حالة المصدر وتوليد بيان الدفعة التجريبية المعزول (`pilot_staging/pilot_manifest.json`) دون تعديل قاعدة البيانات. | **Upstream:** `quality_framework.py`, `legacy_audit.py`, `knowledge.db?mode=ro`.<br>**Downstream:** بوابة اعتماد الدفعة التجريبية. |
| **`vision_qa_client.py`**<br>`AutonomousPipeline/tools/vision_qa_client.py` | `run_ollama_vision_qa()`, `validate_visual_qa_response()` | أساسي (`Phase 5`, `verified`) | عميل فحص الرؤية المحمي بـ `gpu_guard` عبر Ollama `/api/chat` (`think=False, format='json'`, `qwen35-08b-vision:latest`) مع عقد JSON من 9 حقول وتفريغ `keep_alive=0` وإحالة أي خطأ إلى `NEEDS_REVIEW`. | **Upstream:** `Ollama (11434)`, `gpu_guard.py`.<br>**Downstream:** `quality_framework.py` (`vision_fn`), `cross_portal_workflows.py`. |
| **`cross_portal_workflows.py`**<br>`AutonomousPipeline/tools/cross_portal_workflows.py` | `run_unity_csharp_compile_diagnose()`, `run_unity_asset_import_verify()`, `run_unity_development_validation()`, `inspect_unity_prefab_yaml()`, `get_workflows_status()` | أساسي (`Phase 7`, `verified`) | مسارات العمل النشطة عبر البوابات: ترجمة وتشخيص C# عبر MSBuild 18.12 / .NET 11 (`unity_csharp_compile_diagnose`)، استيراد وفحص Prefab في Unity (`unity_asset_import_verify`)، والمسار المدمج (`unity_development_validation`) مع عقد Visual QA. | **Upstream:** `tool_capability_registry.py`, `vision_qa_client.py`, MSBuild / `.NET 11`, `UnityAssetLab`.<br>**Downstream:** `control_center.py` (`GET /api/workflows`). |
| **`watchdog_inbox.py`**<br>`Assets/_Pipeline/watchdog_inbox.py` | `InboxEventHandler` (`L28`), `main()` (`L109`) | أساسي (`watchdog`) | يراقب `Assets/00_Inbox_Downloads` لحظياً (يتجاهل `.crdownload`) ويطلق `process_inbox_downloads.py` تلقائياً عند استقرار أي ملف جديد. | **Upstream:** `watchdog`, `process_inbox_downloads.py`.<br>**Downstream:** `start_all_services.py`, `control_center.py`. |
| **`studio_folder_audit.py`**<br>`Assets/_Pipeline/studio_folder_audit.py` | `run_folder_audit()` (`L41`), `apply_remove_empty_dirs()` (`L97`) | أساسي (`_Pipeline`) | يدقّق المجلدات الفارغة والملفات اليتيمة ويكتب `folder_audit_report.json`. | **Upstream:** `undo_ledger.py`, `G:\Games-dev\Assets`.<br>**Downstream:** `control_center.py`, `workflows/studio_cycle.py`, `studio_auto_organizer.py`. |
| **`studio_tools.py`** & **`workflows/studio_cycle.py`** | `get_studio_health()` (`L31`), `run_studio_maintenance_cycle()` (`L149`) / `run_maintenance_cycle()` (`L44`) | أساسي (`AutonomousPipeline`) | أدوات الفحص الصحي (HTTP + DB + GPU lock + Inbox) وتنفيذ خطوات الصيانة المسموحة للوكلاء الفرعيين. | **Upstream:** `config.json`, `knowledge.db`, `studio_folder_audit.py`.<br>**Downstream:** `supervisor.py`, `subagents.py`, `run_3d_team.py`. |
| **`arch_audit.py`**<br>`AutonomousPipeline/tools/arch_audit.py` | `detect_import_cycles()` (`L46`), `find_stub_or_duplicate_files()` (`L77`) | أساسي (`AutonomousPipeline`) | يدقّق انعدام الدورات الاستيرادية (import cycles) والملفات الفارغة/المكررة. | **Upstream:** `ast`.<br>**Downstream:** اختبارات `tests/test_arch_audit.py` فقط (**غير مستدعى في وقت التشغيل**). |
| **`ai_router.py`**<br>`Assets/_Pipeline/ai_router.py` | `PromptGuardLayer` (`L171`), `CloudProviderPool` (`L215`), `is_gpu_locked()` (`L162`) | أساسي (`_Pipeline`) | يوجّه استدعاءات النص/الرؤية لسكربتات `_Pipeline` مع طبقة حماية `PromptGuardLayer` وتخزين مؤقت `studio_ai_cache.py`. | **Upstream:** `studio_core.py`, `studio_ai_cache.py`, `Ollama (11434)`.<br>**Downstream:** `ingestion_classifier.py`, `process_inbox_downloads.py`, `ingest_pbr_mega_library.py`, `expand_xps_packs_to_characters.py`, `smart_scene_finder.py`. |

### 2.5 أدوات خارجية مثبتة في `G:\Games-dev\Tools\` (الحالة الفعلية للربط)

| الأداة / المجلد | المصدر | حالة الربط الفعلي في الكود |
| :--- | :--- | :--- |
| `Tools/ComfyUI` + `ComfyUI-Hunyuan3d-2-1` + `ComfyUI-MVAdapter` | مدمج حديثاً (`port 8188`) | **مربوط بالكامل:** يُدار من `control_center.py` ويُستدعى برمجياً من `comfyui_hunyuan_paint.py` و`studio_gallery_server.py`. |
| `Tools/Game-Asset-Manager` | مدمج حديثاً (`GAM v1.4.6`) | **مربوط جزئياً:** يُطلق عبر `POST /api/open-tool` (`tool="gam"`) أو `START_GAME_ASSET_MANAGER.bat`. |
| `Tools/material-maker` | مدمج حديثاً (`RodZill4/material-maker`) | **مربوط جزئياً:** يُفتح مجلده عبر `POST /api/open-tool` (`tool="material_maker"`). |
| `Tools/AutoRemesher`, `Tools/UniRig`, `Tools/AutoTPose`, `Tools/stable-fast-3d`, `Tools/procedural-music-generator`, `Tools/StableGen`, `Tools/Mat-Baker`, `Tools/open_painter` | مدمجة حديثاً (مستنسخة/إضافات Blender) | **غير مستدعاة تلقائياً من خط الإنتاج بعد** (`StableGen`/`Mat-Baker`/`open_painter` مثبتة كإضافات داخل `Blender 5.3`; `UniRig`/`AutoRemesher` مفحوصة الوجود فقط في `mesh_optimizer.py :: check_tools`). |

---

## 3. نقاط التهيئة والتخصيص (Configuration & Customization Points)

| الملف | الوظيفة | أبرز ما يُعدَّل فيه |
| :--- | :--- | :--- |
| **`AutonomousPipeline/config.json`** | الإعداد الرئيسي للوكلاء وخط 3D والمهل | `runtime.cycle_interval_seconds`, `models.*`, `team_3d_settings` (`resolution`, `samples`, `glb_image_format`, `vision_qa_model`), `mcp_servers.blenderwright`, تعريفات `subagents` و`team_3d_subagents`, و`workflows.allowed_legacy_scripts`. |
| **`AutonomousPipeline/control_center.py`** | تسجيل الخدمات والمسارات الدفعية (`8787`) | قواميس `SERVICES` (`L45`)، `DISPATCH_JOBS` (`L120`)، `_GPU_TRACKS` (`L498`)، و`cmd_map` (`L519`). |
| **`Assets/_Pipeline/studio_gallery_server.py`** | تسجيل نقاط API الخاصة بالمعرض (`8765`) | دوال `do_GET()` (`L69`) و`do_POST()` (`L280`)، امتدادات التصدير `game_exts` (`L411`)، ومسار التصدير إلى Unity (`UnityAssetLab\Assets\StudioImport`). |
| **`Assets/_Pipeline/layer3_build_studio_gallery.py`** | تصميم واجهة `GALLERY.html` وأزرار المعاينة | منطق التصفية والبطاقات، شريط أزرار المودال (`L1282`)، ومحرك المعاينة 3D (`<model-viewer>` / `Online3DViewer` في `L1386–L1455`). |
| **`UnityAssetLab/Packages/manifest.json`** | حزم Unity وOpenUPM | `com.unity.cloud.gltfast` (`6.10.1`)، `com.ivanmurzak.unity.mcp` (`0.19.1`)، و`scopedRegistries`. |
| **`Tools/ComfyUI/user/default/workflows/Hunyuan3D_Paint_Studio.json`** | قالب الإكساء 360° في ComfyUI | إعدادات الكاميرا (`Hy3D21CameraConfig`) والدقة (`view_size`, `steps`, `texture_size`). |
| **`AGENTS.md`** & **`.agents/rules/*.md`** | الدستور الإلزامي وقواعد الوكلاء | قاعدة `verification-before-completion` الحرفية، حدود العتاد (`gpu.lock`, `Unity 7800`)، ومؤشرات المراجع المعتمدة. |


---

## 9. إضافات المرحلة 1 (`Phase 1 Controlled Upgrade — 2026-12-05`)

| الملف | الوظيفة | المداخل الرئيسية |
| :--- | :--- | :--- |
| **`AutonomousPipeline/tools/legacy_audit.py`** | محرك التدقيق الهيكلي والنسخ الاحتياطي وتوثيق بصمات الملفات الأصلية | `backup_database()`, `build_manifest()`, `verify_manifest()`, `run_audit()`, `apply_findings()` |
| **`AutonomousPipeline/tools/gpu_guard.py`** | حارس العزل الموحّد لكرت `RTX 5060` عبر `Assets/_Pipeline/gpu.lock` | `gpu_job()`, `comfy_free()`, `health_check()`, `is_unhealthy()` |
| **`Assets/_Pipeline/unified_search.py`** | واجهة البحث الموحد (`FTS5` + `txtai` + `smart_scene_finder` عبر `rrf_fuse`) | `unified_search()`, `fuse_engine_rankings()`, و`GET /api/search` في `studio_gallery_server.py` |
| **`AutonomousPipeline/control_center.py`** | تسجيل مسارات `rescue_corrupt`, `close_non3d`, `legacy_audit` + `POST /api/dispatch-cancel/<track>` | `DISPATCH_JOBS`, `_run_dispatch_worker()`, `cancel_dispatch()` |
| **`AutonomousPipeline/tests/test_phase1_audit_and_search.py`** | اختبارات وحدة المرحلة 1 (14 اختباراً بدون GPU وبقواعد مؤقتة) | `TestPhase1AuditAndSearch` (`34/34` إجمالي) |

---

## 10. إضافات المرحلة 7 والمهام المؤجلة (`Stage 8 .venv_cu130 + Live Visual QA — 2026-12-06`)

| المكوّن والمسار | الوظيفة | الحالة المتحققة |
| :--- | :--- | :--- |
| **`Tools/ComfyUI/.venv_cu130`** | بيئة ComfyUI معزولة (`Python 3.11`, `PyTorch 2.14.1+cu130`, `nvcc 13.5.37` عبر حزم NVIDIA الرسمية داخل `nvidia\cu13`) مع إبقاء `Tools/ComfyUI\.venv` (`torch 2.7.1+cu128`) دون تعديل | **VERIFIED (`RTX 5060 sm_120`)** — `custom_rasterizer_kernel.cp311-win_amd64.pyd` و`mesh_inpaint_processor.cp311-win_amd64.pyd` مُجمّعان ومُختبران حياً (`HIT_PIXELS=496`, `VRAM=0.0 MB` بعد التفريغ) |
| **`AutonomousPipeline/tools/cross_portal_workflows.py` + `vision_qa_client.py`** | ربط الفحص البصري المحلي (`qwen35-08b-vision:latest` عبر Ollama `/api/chat`, `think=False, format='json'`) مع `attach_visual_qa_result()` تحت `gpu_guard` | **VERIFIED LIVE (`4.51s`, 9/9 schema valid, `3461→3460 MiB` clean unload)** |
| **حزم Unity الاختيارية (`Convai SDK`, `Ultimate Preview`)** | فحص الذاكرة المخبئية المحلية (`%AppData%\Unity\Asset Store-5.x`, `%LocalAppData%\Unity\cache`, `Assets\06_Engine_Packages_Tools`, `00_Inbox_Downloads`) | **MISSING LOCALLY (`0 matches`)** — تتطلب تنزيلاً يدوياً من Unity Asset Store / Convai GitHub |

---

## 11. المرحلة 8 — المرحلتان 0 و1 (`Infrastructure Verification, Four-Portal & Antigravity Inventory, Gameplay Audit — 2026-12-06`)

- **البوابات الأربع (جرد حي دون تعديل):**
  - **Blender `5.3.0` (`Python 3.13.13`):** `8` إضافات مفعّلة فعلياً (`bl_pkg`, `cycles`, `io_anim_bvh`, `io_curve_svg`, `io_mesh_uv_layout`, `io_scene_fbx`, `io_scene_gltf2`, `pose_library`) + `7` إضافات على القرص غير مفعّلة افتراضياً (`blenderwright`, `Mat-Baker`, `open_painter`, `stablegen`, `camera_shakify`, `dynamic_parent`, `wiggle_2.py`) + `4` عمال headless.
  - **ComfyUI (`8188`):** `.venv` (`torch 2.7.1+cu128` محفوظ) + `.venv_cu130` (`torch 2.14.1+cu130`, `nvcc 13.5.37`, `custom_rasterizer_kernel` + `mesh_inpaint_processor` مُختبران حياً على `RTX 5060 sm_120`). `ComfyUI-Hunyuan3d-2-1` متحقق؛ `ComfyUI-Manager` و`ComfyUI-MVAdapter` مثبتان غير متحققين؛ `0` نماذج 2D diffusion في `models/checkpoints|loras|vae|controlnet`.
  - **Unity `6000.6.10f1` (`UnityAssetLab`):** `Cinemachine 6.6.0`, `Timeline 6.6.0`, `Splines 2.9.2`, `InputSystem 1.20.1`, `AI Navigation 2.0.10`, `ProBuilder 6.1.3`, `URP 17.6.0`, `glTFast 6.10.1`, `Test Framework 1.8.0`, و`10` وحدات Unity MCP، بالإضافة إلى الحزم الخمس المثبتة (`Animation Rigging 6.6.0`, `VFX Graph 17.6.0`, `Behavior 1.0.17`, `Terrain Tools 5.3.4`, `Addressables 2.11.2`).

---

## 12. المرحلة 10 — الاستوديو الموحّد للتوليد والترميم وLocalAI (`2026-12-07`)

| المكوّن والمسار | الوظيفة | الحالة المتحققة |
| :--- | :--- | :--- |
| **`AutonomousPipeline/studio_dashboard_ui.py`** | الواجهة الرسمية الموحّدة (`http://127.0.0.1:8787/`) — 4 صفحات عربية (`الترميم`، `التوليد والذكاء`، `قوالب ComfyUI التفاعلية`، `الخدمات وMCP`) مع نافذة تنفيذ مدمجة، عدّاد زمني حقيقي، اختيار النموذج وإحصائياته، ومقارنة (قبل / بعد) | **VERIFIED LIVE (`200 OK`)** |
| **`AutonomousPipeline/tools/studio_job_runner.py`** | محرك تشغيل المهام بالخلفية مع تتبع التقدم الحقيقي (`SDXL Turbo`, `Hunyuan3D-2.1 PBR`, `Blender Cleanup/Smooth/Smart UV`, `Blender LOD+UCX + gltf-transform`, `URP MaskMap`, `Auto-Rigify`, `F3D Preview`, `LocalAI`) | **VERIFIED LIVE** |
| **`AutonomousPipeline/tools/studio_repair_engine.py`** | الفاحص الهندسي العميق لملفات `GLB` (`_inspect_glb_deep` + توصية LocalAI)، نظام الاعتماد الصريح (`approve_staged_job` / `discard_staged_job` مع `_studio_backup/`), سجل النماذج (`/api/models/catalog`), ومحرّك معاينات قوالب ComfyUI (`274/274` منها `95` تفاعلية) | **VERIFIED LIVE (`exit 0`)** |
| **`AutonomousPipeline/tools/studio_registry.py`** & **`resource_orchestrator.py`** & **`game_asset_prep_worker.py`** | سجل الخدمات والقدرات، حارس الموارد (VRAM/RAM)، وعامل تجهيز مجسمات الألعاب ودمج `URP MaskMap`، وتصنيف النتائج غير الناجحة جزئياً كـ `job_partial` مع الاحتفاظ بنتيجة العمل وملخص عدّادات الأصول الناجحة والفاشلة في Strict Relink | **VERIFIED (`13/13` unit tests OK at Phase 10)** |
| **`Tools/LocalAI/local-ai.exe`** (`v5.2.0`, port `8080`) | خادم الاستدلال المحلي على الرام (`windows-llama-cpp` + `qwen2.5-1.5b-instruct-q4_k_m.gguf`) مربوط كمزود أول (`localai_ram`) في `hybrid_gateway.py` (`8788`) | **VERIFIED LIVE (`200 OK` Arabic reply)** |
  - **Visual Studio 2026 (`18.12.12412.261`):** `.NET SDK 11.0.100`, `MSBuild 18.12.3`, `MSVC 14.52.37025`, `39` امتداداً (تشمل `VS Tools for Unity`, `HLSL Tools`, `UnityShaderSupport`, `MCP AI Server`).
- **جرد Antigravity (قراءة فقط):** `14` خادم MCP (`13` مفعّل، `docker` معطّل)، `16` إضافة (`context7` و`superpowers` مفعّلتان؛ `14` معطّلة أبرزها `unity 0.1.10-beta` و`egm`)، `22` مهارة مستخدم عامة + `16` مهارة مدمجة.
- **القرار النهائي:** `CONDITIONALLY_READY` لبناء معمارية المرحلة 8 (Stage 2) عند تفويض المستخدم.

---

## 12. التوحيد المعماري والترقية المحكومة (`Unified Studio Consolidation — 2026-12-06`)

- **الأداة الإضافية الجديدة:** `AutonomousPipeline/tools/game_asset_prep_worker.py` (`LOD0/LOD1/LOD2` للمجسمات الثابتة، مصادمات `UCX_` محدبة، فحص محاور العجلات والتحويلات، حزم `URP MaskMap` على CPU بدون تبعيات خارجية، تصدير مرحلي `.glb`/`.fbx` تحت `gpu_guard`) مع اختبارات `tests/test_phase8_game_asset_prep_worker.py` (`3/3 OK`).
- **منسّق الموارد الهجين (`resource_orchestrator.py`):** `AutonomousPipeline/tools/resource_orchestrator.py` مبني فوق `gpu_guard.py` (دون قفل منافس) لفحص VRAM وRAM الحيين وحالات `WAITING_FOR_USER_APPROVAL_TO_CLOSE_APPS` و`EXTERNAL_SERVER_ONLY` و`LICENSE_REVIEW_REQUIRED` مع تسجيل قياسات JSONL واختبارات `tests/test_phase9_resource_orchestrator.py` (`4/4 OK`). يمكن للـ workload تصنيف نتيجة جزئية لتسجيل `job_partial` وإرجاع تفاصيلها دون الإبلاغ عن نجاح كامل؛ وفي Strict Relink تبقى تحديثات الأصول الناجحة محفوظة ويعيد الملخص عدّادات `passed`/`failed`.
- **لوحة التحكم الموحدة وسجل الخدمات (`studio_registry.py` + `control_center.py /unified`):** `AutonomousPipeline/tools/studio_registry.py` (فصل `7800` Unity MCP و`7801` Unity CLI و`AI Game Developer Cloud Relay`، جرد حقيقي لعقد وملفات ComfyUI، 12 حالة قياسية للأدوات، وخطة طابور الـ 975 بالقراءة فقط) مدمجة في لوحة التحكم الموحدة على `http://127.0.0.1:8787/unified` بسبعة أقسام (`Overview`, `Asset Library`, `Generation Center`, `Production Pipeline`, `Resource Center`, `Services & Ports`, `System Admin`) مع اختبارات `tests/test_phase10_unified_studio.py` (`5/5 OK`).
- **عقدة `ComfyUI-GGUF` (Apache 2.0):** مثبّتة في `Tools/ComfyUI/custom_nodes/ComfyUI-GGUF` دون تنزيل أوزان ضخمة، ووثيقة الإغلاق المعماري `docs/architecture/STUDIO_BACKBONE_FINALIZATION.md`.
- **ترقيات Blender 5.3 المعتمدة:** تفعيل `rigify` و`node_wrangler` وتثبيت الإضافات الرسمية `cell_fracture`, `mio3_uv`, `bool_tool`, `sapling_tree_gen`, `mpfb` (CC0) من `extensions.blender.org` (جميعها متحققة `(True, True)`).
- **سلسلة ضغط وتحسين GLB المعزولة (`Tools/gltf-pipeline`):** تثبيت `@gltf-transform/cli 4.5.1` + `meshoptimizer` (MIT) مع تحقق حي (`68.9%` ضغط `EXT_meshopt_compression` خلال `7ms` متوافق مع `Unity glTFast 6.10.1`).
- **الحجر العكسي:** نقل `antigravity_blender_link.py` المتجاوز إلى `AutonomousPipeline/_quarantine_noncompliant/superseded_helpers/` مع نسخة احتياطية كاملة (`docs/architecture/SAFE_CLEANUP_MANIFEST.md`).
- **الوثائق المعمارية الموحّدة (`G:\Games-dev\docs\architecture\`):** `UNIFIED_CAPABILITY_REGISTRY.md`, `UNIFIED_STUDIO_ARCHITECTURE.md`, `TOOL_CONSOLIDATION_DECISIONS.md`, `GAMEPLAY_ENGINEERING_ROADMAP.md`, `SAFE_CLEANUP_MANIFEST.md`, `COMFYUI_ENVIRONMENT_CUTOVER_PLAN.md`, `GLOBAL_TOOL_SELECTION_REPORT.md`, `ASSET_LIBRARY_AUDIT_AND_STRATEGY.md`.
