# SYSTEM_TOOLS_INDEX.md — الخريطة الهندسية لأدوات نظام Games-dev

مرجع تقني موحد للأدوات الفعلية في `G:\Games-dev` مبني حصراً على الكود المصدري الحالي (دون افتراضات).

---

## 1. مسار التدفق العام (Execution Flow)

```text
START_STUDIO_ALL.bat
  └─► AutonomousPipeline/start_all_services.py :: main() [L74]
        ├─► [Gate] compliance_gate.py :: audit_all_agents_and_quarantine() [L40]
        ├─► control_center.py (HTTP 127.0.0.1:8787)          ← لوحة التحكم والتشغيل الدفعي + GPU Lock
        ├─► hybrid_gateway.py (HTTP 127.0.0.1:8788)          ← بوابة LLM؛ المزود تحدده إعدادات المسار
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
| **`StudioAutoPrefabImporter.cs`**<br>`UnityAssetLab/Assets/Editor/StudioAutoPrefabImporter.cs` | `OnPostprocessAllAssets()` (`L17`), `RebuildAllStudioPrefabs()` (`L37`) | مدمج (`Unity glTFast` + Unity Editor) | يراقب مجلد `Assets/StudioImport/` داخل Unity، وبمجرد وصول أي `.glb/.gltf/.fbx/.obj` يبني منه تلقائياً `.prefab` داخل `Assets/StudioPrefabs/`. | **Upstream:** `com.unity.cloud.gltfast` المعلن `6.14.1` في manifest؛ افحص النسخة المحلولة في lock، و`studio_gallery_server.py` (`POST /api/export-unity`).<br>**Downstream:** Unity Editor AssetPostprocessor. |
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
| **`hybrid_gateway.py`**<br>`AutonomousPipeline/hybrid_gateway.py` | `HybridRouteController` (`L32`), `GatewayHandler` (`L153`), `main()` (`L236`) | أساسي (`HTTP 127.0.0.1:8788`) | بوابة OpenAI-compatible توجّه الطلبات إلى المزود المحدد في الإعدادات (مثل LocalAI وOllama والمزودين السحابيين)، مع circuit breaker وcooldown وسجل `logs/hybrid_gateway_routes.jsonl`. لا تفترض مزوداً افتراضياً خارج الإعداد الفعلي. | **Upstream:** إعدادات المزودين وواجهاتهم؛ حماية GPU عند المسارات التي تستخدمه.<br>**Downstream:** `start_all_services.py`, `control_center.py`, `run_3d_team.py`. |
| **`compliance_gate.py`**<br>`AutonomousPipeline/tools/compliance_gate.py` | `audit_all_agents_and_quarantine()` (`L40`) | أساسي (`AGENTS.md` Gate) | يتحقق من وجود قاعدة `verification-before-completion` الحرفية في كل وكيل نشط ويعزل أي سكربت غير ممتثل في `_quarantine_noncompliant/`. | **Upstream:** `AutonomousPipeline/`, `Assets/_Pipeline/`.<br>**Downstream:** `start_all_services.py`, `supervisor.py`, `control_center.py`, `run_3d_team.py`, `subagents.py`. |
| **`quality_framework.py`**<br>`AutonomousPipeline/tools/quality_framework.py` | `evaluate_asset_quality()`, `record_quality_validation()`, `detect_asset_category()`, `summarize_quality_validations()` | أساسي (`Phase 3`, `v3.0.0`) | إطار قبول الجودة الاحترافية: 13 ملف قبول فئوي (`QUALITY_PROFILES`)، فحوصات حتمية للـ 3D والصور والـ PBR والعظام، فصل الرؤية والمراجعة البشرية، وحفظ الإثباتات في `asset_quality_validations`. | **Upstream:** `legacy_audit.py`, `studio_core.py`, `knowledge.db`.<br>**Downstream:** `production_pipeline.py`, `reprocess_queue_worker.py`, `control_center.py` (`/api/phase3-status`). |
| **`tool_capability_registry.py`**<br>`AutonomousPipeline/tools/tool_capability_registry.py` | `build_capability_registry()`, `discover_unity_portal()`, `discover_visualstudio_portal()`, `resolve_capability()` | أساسي (`Phase 6`, `v4.0.0`) | أداة اكتشاف/توجيه قدرات Blender وComfyUI وUnity وVisual Studio؛ الأعداد والحالات المعادة وصفية وليست دليلاً على تفعيل البرنامج أو نجاح جودة المخرج. أعد الفحص الحي قبل أي ادعاء تشغيلي. | **Upstream:** `UnityAssetLab`, `VS 2026`, `Tools/`, إعداد MCP، المنافذ المعرفة في الإعدادات.<br>**Downstream:** `control_center.py` (`/api/unity-portal`, `/api/vs-portal`, `/api/capabilities`, `/api/phase3-status`). |
| **`production_pipeline.py`**<br>`AutonomousPipeline/tools/production_pipeline.py` | `WORKFLOW_SPECS`, `select_workflow_for_asset()`, `execute_production_workflow()` | أساسي (`Phase 3`, `v3.0.0`) | خطوط الإنتاج الـ 7 المنضبطة (ComfyUI + Blender 5.3) المرتبطة بـ `gpu_guard.py` وبوابة الجودة `quality_framework.py` مع فصل تام للمخرجات عن الأصول الأصلية. | **Upstream:** `quality_framework.py`, `gpu_guard.py`, `comfyui_hunyuan_paint.py`, `run_3d_team.py`.<br>**Downstream:** `control_center.py`, `reprocess_queue_worker.py`. |
| **`legacy_requalification.py`**<br>`AutonomousPipeline/tools/legacy_requalification.py` | `build_requalification_record()`, `compute_requalification_priority()`, `generate_pilot_proposal()`, `prepare_pilot_staging_manifest()`, `classify_source_state()` | أساسي (`Phase 4+5`, قراءة فقط) | معمارية إعادة تأهيل الأصول القديمة وتصنيف حالة المصدر وتوليد بيان الدفعة التجريبية المعزول (`pilot_staging/pilot_manifest.json`) دون تعديل قاعدة البيانات. | **Upstream:** `quality_framework.py`, `legacy_audit.py`, `knowledge.db?mode=ro`.<br>**Downstream:** بوابة اعتماد الدفعة التجريبية. |
| **`vision_qa_client.py`**<br>`AutonomousPipeline/tools/vision_qa_client.py` | `run_ollama_vision_qa()`, `validate_visual_qa_response()` | أساسي (`Phase 5`, `verified`) | عميل فحص الرؤية المحمي بـ `gpu_guard` عبر Ollama `/api/chat` (`think=False, format='json'`, `qwen35-08b-vision:latest`) مع عقد JSON من 9 حقول وتفريغ `keep_alive=0` وإحالة أي خطأ إلى `NEEDS_REVIEW`. | **Upstream:** `Ollama (11434)`, `gpu_guard.py`.<br>**Downstream:** `quality_framework.py` (`vision_fn`), `cross_portal_workflows.py`. |
| **`cross_portal_workflows.py`**<br>`AutonomousPipeline/tools/cross_portal_workflows.py` | `run_unity_csharp_compile_diagnose()`, `run_unity_asset_import_verify()`, `run_unity_development_validation()`, `inspect_unity_prefab_yaml()`, `get_workflows_status()` | أساسي (`Phase 7`, `verified`) | مسارات العمل النشطة عبر البوابات: ترجمة وتشخيص C# عبر MSBuild 18.12 / .NET 11 (`unity_csharp_compile_diagnose`)، استيراد وفحص Prefab في Unity (`unity_asset_import_verify`)، والمسار المدمج (`unity_development_validation`) مع عقد Visual QA. | **Upstream:** `tool_capability_registry.py`, `vision_qa_client.py`, MSBuild / `.NET 11`, `UnityAssetLab`.<br>**Downstream:** `control_center.py` (`GET /api/workflows`). |
| **`watchdog_inbox.py`**<br>`Assets/_Pipeline/watchdog_inbox.py` | `InboxEventHandler` (`L28`), `main()` (`L109`) | أساسي (`watchdog`) | يراقب `Assets/00_Inbox_Downloads` لحظياً (يتجاهل `.crdownload`) ويطلق `process_inbox_downloads.py` تلقائياً عند استقرار أي ملف جديد. | **Upstream:** `watchdog`, `process_inbox_downloads.py`.<br>**Downstream:** `start_all_services.py`, `control_center.py`. |
| **`studio_folder_audit.py`**<br>`Assets/_Pipeline/studio_folder_audit.py` | `run_folder_audit()` (`L41`), `apply_remove_empty_dirs()` (`L97`) | أساسي (`_Pipeline`) | يدقّق المجلدات الفارغة والملفات اليتيمة ويكتب `folder_audit_report.json`. | **Upstream:** `undo_ledger.py`, `G:\Games-dev\Assets`.<br>**Downstream:** `control_center.py`, `workflows/studio_cycle.py`, `studio_auto_organizer.py`. |
| **`studio_tools.py`** & **`workflows/studio_cycle.py`** | `get_studio_health()` (`L31`), `run_studio_maintenance_cycle()` (`L149`) / `run_maintenance_cycle()` (`L44`) | أساسي (`AutonomousPipeline`) | أدوات الفحص الصحي (HTTP + DB + GPU lock + Inbox) وتنفيذ خطوات الصيانة المسموحة للوكلاء الفرعيين. | **Upstream:** `config.json`, `knowledge.db`, `studio_folder_audit.py`.<br>**Downstream:** `supervisor.py`, `subagents.py`, `run_3d_team.py`. |
| **`arch_audit.py`**<br>`AutonomousPipeline/tools/arch_audit.py` | `detect_import_cycles()` (`L46`), `find_stub_or_duplicate_files()` (`L77`) | أساسي (`AutonomousPipeline`) | يدقّق انعدام الدورات الاستيرادية (import cycles) والملفات الفارغة/المكررة. | **Upstream:** `ast`.<br>**Downstream:** اختبارات `tests/test_arch_audit.py` فقط (**غير مستدعى في وقت التشغيل**). |
| **`ai_router.py`**<br>`Assets/_Pipeline/ai_router.py` | `PromptGuardLayer` (`L171`), `CloudProviderPool` (`L215`), `is_gpu_locked()` (`L162`) | أساسي (`_Pipeline`) | يوجّه استدعاءات النص/الرؤية لسكربتات `_Pipeline` مع طبقة حماية `PromptGuardLayer` وتخزين مؤقت `studio_ai_cache.py`. | **Upstream:** `studio_core.py`, `studio_ai_cache.py`, `Ollama (11434)`.<br>**Downstream:** `ingestion_classifier.py`, `process_inbox_downloads.py`, `ingest_pbr_mega_library.py`, `expand_xps_packs_to_characters.py`, `smart_scene_finder.py`. |

### 2.5 المزودان المحليان وتوزيع النماذج المقترح

**القرار النهائي للبحث — الاحتفاظ بالمزودين مع فصل واضح للأدوار؛ الاختيار ليس مبنياً على مخزون النماذج:**

- **Ollama هو مسار الاستدلال المحلي الأبسط والأكثر مباشرة للتطبيقات الحالية.** يدعم API متوافقاً مع OpenAI، tool calling وvision وstructured outputs وembeddings، ويمكنه استيراد GGUF/Safetensors من مسار خارجي عبر `Modelfile` ثم تسجيله بـ`ollama create`. المستخدم أكد أيضاً تشغيل GGUF من خارج مخزن Ollama عبر مسار Hermes؛ لذلك لا يُعد وجود النموذج في مخزن Ollama شرطاً ولا سبباً حاسماً للاختيار. اختبار سابق وجد أن `functiongemma-270m-it-BF16` أعاد صيغة نداء أداة غير قياسية؛ يجب تقييم كل نموذج/قالب، لا التعميم على المزود أو على حجم صغير.
- **LocalAI ليس مجرد بديل RAM ولا مجرد قائمة نماذج.** جدول التوافق الرسمي يسرد backends متعددة للنص والرؤية والتضمينات وASR/TTS والصوت والصورة/الفيديو وإعادة الترتيب، مع درجات تسريع مختلفة مثل CPU/CUDA/Vulkan. كما يقدم دورة MCP server-side وsaved agents وskills/collections. هذه مساحة تكامل أوسع ومبرر حقيقي للاحتفاظ به كمنصة متخصصة، لكن أسماء العائلات في الجدول لا تثبت أن كل backend/model متاح في نسخة Windows المثبتة أو أن كل مسرّع متوافق مع RTX 5060؛ يجب تثبيت backend المحدد واختباره.
- **الأدوار المقترحة:** Ollama هو الافتراضي لطلبات LLM المباشرة، النماذج المتخصصة، والنماذج البصرية الصغيرة. LocalAI يُختار صراحةً عندما نحتاج دورة MCP/agent على الخادم أو backend غير مغطى عملياً في المسار الحالي (خصوصاً ASR/TTS أو نموذج/صيغة إضافية). لا نشغّل inference مكرراً على المزودين للطلب نفسه ولا نستخدم fallback آلياً يبدّل النموذج بصمت. يبقى `hybrid_gateway.py` نقطة الدخول مع provider/model صريحين لكل مهمة.
- **ذاكرة الوكلاء ليست ميزة تلقائية لأي مزود:** LocalAI يتيح تعريف agents وskills وcollections وMCP، لكنه لا يغني عن ذاكرة مشروع موثوقة ومتحكم بها. تُحفظ الحالة طويلة الأمد في قاعدة/طبقة ذاكرة التطبيق مع صلاحيات واحتفاظ واضحين؛ شخصية النموذج تعليمات system مستقلة عن ذاكرة الوقائع.
- **إعادة استخدام الوزن ليس معيار الحسم:** Ollama يستورد GGUF خارجي عبر `Modelfile`; LocalAI يقبل مصادر محلية/ملفات و`ollama://` من سجل Ollama، ويشترط `MODELS_PATH` لبعض تدفقات `file://`. هذه طرق تهيئة وليست دليلاً على مشاركة الملف في مكانه دون نسخ أو على حفظ template/context. إن كانت مشاركة التخزين مطلوبة، اختبر نموذجاً واحداً بعد اختيار المزود بناءً على قدرات الخدمة.
- **الموارد والجودة:** 8GB VRAM لا تمنع تشغيل نموذج أكبر مع offload إلى RAM/CPU، لكنها لا تضمن سرعة أو تفاعلية جيدة؛ حجم الملف وحده أو عدد parameters ليس معيار fit. قياس الحجم الفعلي/quantization، السياق وKV cache، تقسيم CPU/GPU، latency، جودة المهمة، واستقرار الأداة مطلوب. يظل قفل GPU قاعدة تمنع تزامن Ollama GPU وLocalAI CUDA وComfyUI وBlender.

#### محفظة مرشحة مستقلة عن النماذج المثبتة

الأسماء التالية أمثلة مرشحة للاختبار وليست ما يفرضه المخزون الحالي، ولا نتائج benchmark للمشروع. اختيار النسخة الكمية والسياق والـbackend أهم من اسم المزود وحده. لا يعتمد أي دور قبل مقارنة عينات حقيقية عربية/إنجليزية من مهام المشروع.

| الخدمة / المهمة | مرشح عام | أين يُشغّل ولماذا | حد القبول |
| :--- | :--- | :--- | :--- |
| المشرف/وكيل عربي متعدد المهام | `Qwen3 8B Q4_K_M` (~5.2GB في صفحة Ollama)؛ `Qwen3 4B` بديل أخف | ابدأ بـOllama لسهولة الخدمة المباشرة؛ نفس GGUF family يمكن تجربته في LocalAI مع backend مناسب | اختبار تعليمات عربية، تلخيص سياق، JSON، واختيار الأدوات. قلل السياق عند ضيق VRAM، ولا تُبقِ النموذج محملاً مع Blender/ComfyUI. |
| مساعد البرمجة (Python/C#/Unity) | `Qwen2.5-Coder 7B Q4_K_M` (~4.7GB)؛ `3B` للمهام القصيرة | Ollama للـcoding endpoint؛ LocalAI بديل إذا أثبت backend `llama.cpp` قيمة تشغيلية | اختبر إصلاح tests وفهم API محلي؛ نموذج صغير جداً ليس معياراً لمراجعة معمارية أو كتابة كود موثوق. |
| استدلال/تخطيط عميق | `Qwen3 8B` في وضع thinking، أو Qwen3 4B للخطوات المعتادة | لا تشغل نموذجاً منفصلاً إلا إذا كسب على عينات التخطيط مقارنةً بالنموذج العام | قارن الدقة والهلوسة والزمن؛ التحقق الحتمي والاختبارات أقوى من حكم LLM منفرد. |
| تنفيذ أدوات وMCP | نموذج instruct يدعم tool calling مثل `Qwen3 8B/4B` | LocalAI عندما نحتاج MCP server-side وagent loop؛ Ollama عندما يدير التطبيق الأدوات بعد تلقي `tool_calls` | تحقق من schema/arguments ورفض الأداة غير المسموحة. MCP allowlist، حد iterations، موافقة للكتابة، وسجل audit إلزامية. |
| فحص رندر/وثائق/صور وOCR مساعد | `Qwen2.5-VL 3B Q4_K_M` (~3.2GB)؛ 7B للتصعيد فقط بعد fit | Ollama كفاحص بصري؛ LocalAI عند نجاح backend بصري محدد | قيّم صور before/after، نصوص عربية، واكتشاف العيب. فحص هندسة mesh بالأرقام منفصل؛ لا يقبل الأصل بناءً على VLM وحده. |
| تصنيف سريع/توجيه الطلبات | قواعد حتمية أولاً؛ نموذج صغير مثل `Qwen3 1.7B` كطبقة احتمالية | أي مزود حسب latency والتكلفة؛ لا تجعل LLM بوابة وحيدة للأمان | اختبر مصفوفة تصنيفات ومخرجات JSON، مع fallback صريح ورفض آمن. |
| Embeddings والبحث الدلالي | `BGE-M3` (567M، ~1.2GB، متعدد اللغات حتى 100+ لغة بحسب بطاقة النموذج) | أبقِ `txtai`/الفهرس الحالي؛ Ollama أو backend embeddings فقط إذا كان تكامل API مفيداً | استخدم النموذج نفسه للفهرسة والاستعلام؛ أعد بناء/إصدار index عند تغيير embedding. اختبر retrieval عربي/إنجليزي قبل التبديل. |
| تحويل الكلام إلى نص | `Whisper` عبر `faster-whisper` أو `whisper.cpp`؛ حجم النموذج يحدد سرعة/دقة | LocalAI مفيد إذا كان backend speech المحدد متاحاً ومستقراً على Windows؛ وإلا خدمة ASR قائمة مستقلة | اختبار لهجات عربية، ضوضاء، أسماء الأدوات، وWER/تصحيح يدوي. لا تشغل GPU بالتوازي مع Blender أو توليد الصور. |
| توليد صوت عربي (TTS) | لا يوجد فائز معتمد الآن؛ قصّر القائمة حسب دعم العربية والترخيص وجودة الصوت | LocalAI يسهل تجربة عدة TTS backends، لكنه لا يضمن voice عربي أو جودة نطق | اختبار سمعي عربي للأرقام والأسماء التقنية، حقوق الصوت/الاستنساخ، وثبات النبرة قبل اختيار النموذج. |
| توليد/إكساء الصور و3D | أبقِ `ComfyUI` لمسارات الصور وHunyuan3D، و`Blender` للتجهيز والتحقق | لا تنقل هذه المسارات إلى LocalAI لمجرد ظهوره في جدول التوافق؛ اختبره كبديل منفصل فقط | الجودة وسير العمل الحاليان أهم من توحيد API؛ RTX 5060 8GB و`gpu.lock` يفرضان التسلسل. |

#### قائمة مزودي السحابة الحالية

قائمة النماذج الديناميكية الموجودة في `Assets/_Pipeline/hermes_cloud_catalog.json` ليست مستنداً مرجعياً ولا ضماناً للتوفر: لقطة `2026-11-30` تحصي 9 أسماء مزودين و531 معرّف نموذج إجمالاً، وتحتاج تحديثاً والتحقق من API والترخيص والتكلفة قبل التوجيه.

| المزود حسب إعداد المشروع | طبيعة التكامل | ملاحظة التشغيل |
| :--- | :--- | :--- |
| `openrouter` | مجمّع لعدة جهات ونماذج | يمكن ضبط ترتيب/تصفية مزودي التنفيذ عند استخدام واجهة التوجيه المناسبة؛ راقب ميزانية الحساب وحدود كل نموذج. |
| `ai-gateway` | بوابة نماذج عبر `ai-gateway.vercel.sh` | تحقق من حدود الحساب والخصائص والخصوصية لكل upstream؛ الاسم هنا لا يعني Cloudflare AI Gateway. |
| `gemini` | واجهة Google Gemini مباشرة | الكتالوج يضم مرشحين نص/رؤية؛ الكود الحالي يثبت اسم نموذج في المسار الخاص، لذا يلزم إصلاح التوجيه حسب المهمة قبل الاعتماد. |
| `nvidia` | NVIDIA API/NIM | نماذج نص ورؤية وتضمينات؛ تحقق من model ID والـAPI schema وتوافر الحساب. |
| `ollama-cloud` | استدلال Ollama مستضاف | منفصل عن Ollama المحلي؛ يحتاج key وسياسة بيانات/تسعير واضحة. |
| `workers-ai` | Cloudflare Workers AI | تحقق من account ID، النموذج، Neurons/السقف اليومي وخطة الدفع. |
| `chutes` | مزود استدلال مستضاف متعدد النماذج | راجع أن نموذج القائمة يستجيب فعلياً من الحساب، وأن الـendpoint/صيغة الرؤية/tools متوافقة. |
| `mistral-vibe` | واجهة Mistral/Vibe | تحقق من حدود الـworkspace والـAPI ومدى ملاءمة النموذج لمهمة الكود/النص. |
| `opencode-free` | بوابة نماذج مجانية/مجتمعية | لا تفترض ثبات الحصة أو زمن الخدمة؛ لا تستخدمها لمسار إنتاج حرج أو بيانات حساسة دون تحقق شروطها. |

`CloudProviderPool` في `Assets/_Pipeline/ai_router.py` يعرف هذه الأسماء/المسارات، بينما `AutonomousPipeline/hybrid_gateway.py` يعرّف حالياً مسارات مباشرة مختلفة ومحدودة (LocalAI، Ollama، OpenRouter، NVIDIA، Mistral). لا تخلط بين تهيئة الـGateway واكتشاف الكتالوج: بعض المزودين لا يمرون عبر المسار نفسه.

**مخاطر التوجيه الحالي التي يجب علاجها قبل توسيع الاستخدام:** قائمة الكتالوج قديمة؛ اختيار النموذج يعتمد قواعد أسماء عامة/أول نتيجة لا سجل قدرات موثّق؛ تناوب محلي بمهلة ثابتة 15 ثانية لا يساوي احترام quota؛ catch عام قد ينتقل للمزود التالي دون تصنيف أخطاء HTTP أو `Retry-After`؛ ومسار Gemini الخاص يثبّت اسم نموذج. التناوب لا يجوز استخدامه لتجاوز 429 أو حدود حساب/شروط مزود، ولا لإعادة إرسال طلب قد حُسبت كلفته.

**سياسة الإنتاج:** كل مهمة لها provider/model أساسي محدد وبديل مسموح مكافئ بالقدرة والخصوصية والميزانية؛ استخدام المحلي عند تعذر السحابة أو للبيانات غير المصرح بإرسالها. صنّف الأخطاء: احترام `Retry-After` وbackoff/jitter لحدود 429، فتح قاطع وإشعار عند auth/policy/billing failures (401/403/402)، ومحاولة واحدة محدودة للأخطاء العابرة القابلة لإعادة المحاولة. لا تجرّب عدة مزودين بالتوازي، ولا تدوّر مفاتيح/حسابات للتحايل على حدودهم. سجّل provider/model/status/latency/tokens/cost مع تنقيح الأسرار والـprompts، وضع سقف إنفاق وallowlist بيانات ونماذج.

#### التوزيع الأولي على الوكلاء الحاليين

| الوكيل/النطاق في المشروع | النموذج المرشح | توجيه التنفيذ |
| :--- | :--- | :--- |
| `supervisor` و`fallback` | `Qwen3 8B Q4_K_M`؛ `Qwen3 4B` عند الحاجة لتقليل الموارد | Ollama عبر البوابة؛ نافس النموذج الحالي على مهام التخطيط والتلخيص بالعربية قبل تغيير `config.json`. |
| `inbox_curator` | قواعد/قوائم مسموحة أولاً، ثم `Qwen3 1.7B` لتصنيف الحالات الملتبسة | Ollama؛ لا تجعل النموذج يقرر نقل/حذف ملف أو يتجاوز `.crdownload` وmanual locks. |
| `asset_qa_auditor` | اختبارات/استعلامات حتمية أولاً؛ `Qwen3 4B` لتلخيص الاستثناءات فقط | لا تمنح النموذج سلطة تعديل `knowledge.db` أو إصدار PASS دون دليل أداة. |
| `docs_maintainer` | `Qwen3 4B` مع مخطط إخراج واضح | صياغة/تلخيص فقط؛ مصدر الحقيقة سجل التشغيل والاختبارات، ومراجعة التغييرات تبقى لازمة. |
| `mesh_uv_inspector`, `pbr_material_artist`, `lookdev_photographer` | نموذج `Qwen3 8B` واحد مشترك بالتتابع، لا نسخة محملة لكل وكيل | Ollama للردود/tool calls، أو LocalAI فقط عند توصيل MCP server-side محكوم. قيّد أدوات Blender للأسماء المسموحة وGPU lock. |
| `visual_qa_judge` | `Qwen2.5-VL 3B Q4_K_M`؛ 7B للتصعيد بعد قياس fit | استخدمه لشرح الملاحظات البصرية؛ اجمعه مع قياسات هندسية ومراجعة بشرية قبل اعتماد أصل. |

**ترتيب الفريق المقترح:** نموذج عام واحد للتخطيط، متخصص واحد عند الحاجة (كود أو رؤية أو ASR)، ثم أدوات/اختبارات حتمية؛ لا تُشغّل نماذج كثيرة متوازية ولا تجعل الـagents تتكرر على GPU. استخدم LocalAI كـagent/MCP host عند الحاجة الفعلية، لا لمجرد إنشاء عدد أكبر من الوكلاء.

> التثبيت، الربط البرمجي، والتحقق التشغيلي حالات منفصلة. وجود مجلد أو حزمة لا يثبت وحده أن الأداة جاهزة للإنتاج.

**المراجع الرسمية التي بُنيت عليها المحفظة:** Ollama [استيراد GGUF/Safetensors من مسار خارجي](https://docs.ollama.com/import)، [tool calling](https://docs.ollama.com/capabilities/tool-calling)، وكتالوجات [Qwen3 8B](https://ollama.com/library/qwen3:8b)، [Qwen2.5-Coder 7B](https://ollama.com/library/qwen2.5-coder:7b)، [Qwen2.5-VL 3B](https://ollama.com/library/qwen2.5vl:3b)، [BGE-M3](https://ollama.com/library/bge-m3). LocalAI [جدول توافق backends والنماذج](https://localai.io/docs/models/compatibility-table/)، [تهيئة/استيراد الموديلات](https://localai.io/docs/models/setting-up-models/)، [MCP](https://localai.io/docs/features/mcp/)، و[agents/skills/collections](https://localai.io/docs/features/chats-agents/). التوافق المنشور لا يثبت الأداء المحلي أو الملاءمة التجارية؛ راجع ترخيص كل وزن/صوت قبل الاستخدام.

| البرنامج / الأداة | موقعها أو نقطة الدخول | الدور والارتباط | الحالة وحدود الاستخدام |
| :--- | :--- | :--- | :--- |
| **Blender 5.3** | MSIX install; `AutonomousPipeline/tools/blender_factory_worker.py` and `game_asset_prep_worker.py` | 3D prep, material preservation, separate LOD0/LOD1/LOD2 GLBs, UCX, pivots, `URP MaskMap`, and staged import/export. | Fixture verified: LOD0 is retained when reduced LODs are disabled; UCX restore matches the source mesh name; rigged meshes export with armatures without decimation. Unity now consumes the prep/metadata/per-LOD bundle and builds LODGroup + UCX; production acceptance remains blocked on a real approved asset's visual/geometry/material QA. Do not overlap Blender GPU work with ComfyUI or Ollama GPU jobs. |
| **ComfyUI** | `Tools/ComfyUI`; API `8188`; `custom_nodes/` | محرك workflows للرسم والإكساء؛ `comfyui_hunyuan_paint.py` يرسل workflow ويحرر VRAM عبر `/free`. | `ComfyUI-Hunyuan3d-2-1` هو مسار الإكساء المستخدم؛ ترخيص Tencent Hunyuan3D-2.1 قُبل محلياً بإيصال مربوط ببصمات LICENSE/Notice، لكن أول اختبار PBR منخفض الذاكرة ما زال يحتاج موافقة مستقلة. `ComfyUI-MVAdapter`, `ComfyUI-Manager` و`ComfyUI-GGUF` لا تُعد قدراتها جاهزة لمجرد وجود المجلد. راجع التحقق الحي قبل الاستخدام. |
| **ضغط GLB** | `Tools/gltf-pipeline`; `@gltf-transform/cli` | `studio_job_runner.py` يستدعي `gltf-transform optimize` مع `--compress meshopt` للمسار المختار. | CPU؛ يجب التحقق من فتح الناتج في المستهلك المستهدف. لا تستخدم `--compress false` وتصفه بأنه Meshopt؛ لا يُستنتج تحسن الجودة من نسبة الضغط. |
| **Game-Asset-Manager** | `Tools/Game-Asset-Manager/START_GAME_ASSET_MANAGER.bat` | عارض/مدير اختياري؛ يُفتح من Gallery عبر `POST /api/open-tool` (`tool="gam"`). | تطبيق منفصل عن قاعدة المكتبة؛ لا يُعد محرّك تجهيز تلقائياً. |
| **material-maker** | `Tools/material-maker`؛ فتح عبر `POST /api/open-tool` (`tool="material_maker"`) | تأليف مواد procedural؛ لا يوجد استدعاء إنتاج آلي موثق له في هذا المسار. | مصدر موجود؛ تحقق من binary/التكامل قبل اعتباره جاهزاً. |
| **F3D** | executable خارجي يستدعيه مولد المعاينات | عرض/تصوير ملفات 3D عند الحاجة إلى معاينات؛ لا يغيّر الأصل. | أداة معاينة، وليست بديلاً عن فتح الملف في Unity أو مراجعة الخامات في سياقها. |
| **UniRig, AutoTPose, AutoRemesher, stable-fast-3d, StableGen, Mat-Baker, open_painter, procedural-music-generator** | المجلدات المقابلة تحت `Tools/` أو إضافات Blender | أدوات/مستودعات مرشحة لقدرات متخصصة؛ لا يوجد ما يثبت أن جميعها موصولة بخط الإنتاج. | افصل `source present`, `installed`, `integrated` و`runtime verified`؛ لا تُسجلها كمسارات إنتاج حتى يوجد مستدعٍ واختبار موثق. |

#### اختيار محرّك تجهيز المجسم

- `POST /api/jobs/mesh-cleanup` يمرر `asset_id` و`model_id` إلى `start_mesh_operation_job()`؛ لا يكفي تصنيف الإجراء وحده لتحديد المحرك.
- `blender_lod_meshopt` يوجّه إلى `start_mesh_optimize_job(generate_lods=True, compress_glb=True)`: تحضير Blender المرحلي ثم ضغط `meshopt`.
- `blender_smooth_uv` يوجّه إلى `start_mesh_cleanup_smooth_job()`؛ هذا مسار تنظيف/تنعيم وSmart UV، وليس بديلاً عن LOD/UCX.
- فشل إعداد Blender عندما تكون LOD مطلوبة يجب أن يفشل المهمة بدلاً من تسليم ملف بلا LOD على أنه نجاح. المخرج يبقى مرحلياً وينتظر موافقة المستخدم قبل اعتماد الأصل.
- **قرار الجودة (2026-12-07، superseded 2026-12-12):** كان مسار blender_lod_meshopt متوقفاً بسبب خلط بدائل LOD وعدم وجود مستهلك metadata في Unity. أُعيد تصميم عقد المخرج إلى prep GLB + sidecar + ملفات LOD منفصلة، وأضيف مستهلك Unity LODGroup. ما زال الاعتماد على أصول الإنتاج مشروطاً باختبار أصل حقيقي؛ لا تعتبر نجاح fixture الاصطناعي قبولاً لجودة المركبة.
- **سلامة التشغيل:** القيمة الافتراضية لـ`run_game_asset_prep()` تظل `require_unity_stopped=False` للاختبارات/الاستخدام المعزول، لكن المسار الإنتاجي `studio_job_runner.start_mesh_optimize_job()` يغلّف الاستدعاء داخل `run_orchestrated_job()` ويمرر `require_unity_stopped=True`. بذلك تُطبق بوابة Unity المتوقفة، وقفل GPU، وفحص الموارد/telemetry؛ لا تُغلق التطبيقات تلقائياً، بل تُعاد حالة انتظار موافقة المستخدم عند الحاجة.
- **الحالة النوعية والاختبارات:** أضيفت اختبارات لعقد حزمة LOD المعتمدة، واختبار Unity فعلي في مشروع Sandbox يغطي prefab serialization وLODGroup وUCX وruntime selection. يظل اختبار silhouette/material/scale على أصل إنتاجي مطلوباً قبل اعتماد نتائج المكتبة.

---

## 3. نقاط التهيئة والتخصيص (Configuration & Customization Points)

| الملف | الوظيفة | أبرز ما يُعدَّل فيه |
| :--- | :--- | :--- |
| **`AutonomousPipeline/config.json`** | الإعداد الرئيسي للوكلاء وخط 3D والمهل | `runtime.cycle_interval_seconds`, `models.*`, `team_3d_settings` (`resolution`, `samples`, `glb_image_format`, `vision_qa_model`), `mcp_servers.blenderwright`, تعريفات `subagents` و`team_3d_subagents`, و`workflows.allowed_legacy_scripts`. |
| **`AutonomousPipeline/control_center.py`** | تسجيل الخدمات والمسارات الدفعية (`8787`) | قواميس `SERVICES` (`L45`)، `DISPATCH_JOBS` (`L120`)، `_GPU_TRACKS` (`L498`)، و`cmd_map` (`L519`). |
| **`Assets/_Pipeline/studio_gallery_server.py`** | تسجيل نقاط API الخاصة بالمعرض (`8765`) | دوال `do_GET()` (`L69`) و`do_POST()` (`L280`)، امتدادات التصدير `game_exts` (`L411`)، ومسار التصدير إلى Unity (`UnityAssetLab\Assets\StudioImport`). |
| **`Assets/_Pipeline/layer3_build_studio_gallery.py`** | تصميم واجهة `GALLERY.html` وأزرار المعاينة | منطق التصفية والبطاقات، شريط أزرار المودال (`L1282`)، ومحرك المعاينة 3D (`<model-viewer>` / `Online3DViewer` في `L1386–L1455`). |
| **`UnityAssetLab/Packages/manifest.json`** | الحزم المباشرة وOpenUPM؛ قارنها دائماً بـ`packages-lock.json` | `com.unity.cloud.gltfast` (`6.14.1`)، `com.ivanmurzak.unity.mcp` (`2.0.1`) ووحدات MCP التابعة (`2.1.12`). يوجد اختلاف `com.unity.cinemachine`: manifest يعلن `3.1.8` بينما lock يحلّه إلى `6.6.0`؛ عالجه قبل الاعتماد على إصدار Cinemachine. |
| **`Tools/ComfyUI/user/default/workflows/Hunyuan3D_Paint_Studio.json`** | قالب الإكساء 360° في ComfyUI | إعدادات الكاميرا (`Hy3D21CameraConfig`) والدقة (`view_size`, `steps`, `texture_size`). |
| **`AGENTS.md`** & **`.agents/rules/*.md`** | الدستور الإلزامي وقواعد الوكلاء | قاعدة `verification-before-completion` الحرفية، حدود العتاد (`gpu.lock`, `Unity 7800`)، ومؤشرات المراجع المعتمدة. |


---

## 4. تطوير الأداة والتحقق من ارتباطاتها

قبل تعديل أي أداة، اتبع هذا المسار حتى لا تُغيّر نقطة غير مستعملة أو تعلن نجاحاً غير صحيح:

1. **حدد العقد:** راجع هذا الجدول، ثم اقرأ توقيع الدالة والمدخلات/المخرجات واختباراتها في المصدر.
2. **تتبّع الاتصال:** حدد المستدعي والـ endpoint أو workflow وسجل الخدمة/القدرات وقائمة السماح في `AutonomousPipeline/config.json` عند وجود تشغيل آلي.
3. **افصل الحالات:** وثّق `present`, `configured`, `integrated`, `runtime verified`, و`quality accepted` كلّاً على حدة.
4. **اختبر أصغر عقدة متأثرة** ثم الاختبار الأوسع المناسب، مع الاحتفاظ بنتيجة الأمر الفعلية. مهام GPU/Blender الحقيقية تحتاج العزل والقفل المناسبين.
5. **وثّق التغيير هنا** إذا تغيّر عقد API أو الاعتماد أو المسار أو الارتباط؛ سجّل التغيير الزمني في `CHANGELOG.md`، ولا تنشئ فهرساً موازياً.

| القدرة | المالك الحالي | نقاط الارتباط | ما يجب إثباته قبل التوسعة |
| :--- | :--- | :--- | :--- |
| تنظيف / تنعيم / Smart UV | `studio_job_runner.py` → `start_mesh_cleanup_smooth_job()` | `/api/jobs/mesh-cleanup`; مخرج مرحلي وموافقة المستخدم | عدم تشويه silhouette أو الخامات، ووضوح نوع المعالجة للمستخدم. |
| LOD + UCX | `game_asset_prep_worker.py` عبر `start_mesh_optimize_job()` | `model_id=blender_lod_meshopt`; `gpu_guard`; إخراج مرحلي | وجود LODs ومصادمات صحيحة، حفظ الأصل والخامات، واستيراد ناجح في Unity. |
| ضغط GLB | `gltf-transform optimize --compress meshopt` | `Tools/gltf-pipeline`; مستهلك Unity glTFast | صحة الملف بعد الضغط، دعم المستهلك، وقياس الحجم/الجودة على نسخة اختبارية. |
| استيراد Unity | `StudioAutoPrefabImporter.cs` | `POST /api/export-unity` → `Assets/StudioImport` → Prefab | تحقق prefab والخامات داخل المشروع؛ وجود GLB لا يعني أن الاستيراد اكتمل. |

> **ملاحظة تاريخية:** الأقسام التالية سجلات مراحل بتاريخها وليست جرداً حياً. الأقسام 1–4 وجدول 2.5 أعلاه هي المرجع الحالي للأدوات؛ الأرقام ونتائج التشغيل القديمة لا تُنقل كتأكيد حديث دون إعادة الاختبار.

## سجل تاريخي — المرحلة 1 (`Phase 1 Controlled Upgrade — 2026-12-05`)

| الملف | الوظيفة | المداخل الرئيسية |
| :--- | :--- | :--- |
| **`AutonomousPipeline/tools/legacy_audit.py`** | محرك التدقيق الهيكلي والنسخ الاحتياطي وتوثيق بصمات الملفات الأصلية | `backup_database()`, `build_manifest()`, `verify_manifest()`, `run_audit()`, `apply_findings()` |
| **`AutonomousPipeline/tools/gpu_guard.py`** | حارس العزل الموحّد لكرت `RTX 5060` عبر `Assets/_Pipeline/gpu.lock` | `gpu_job()`, `comfy_free()`, `health_check()`, `is_unhealthy()` |
| **`Assets/_Pipeline/unified_search.py`** | واجهة البحث الموحد (`FTS5` + `txtai` + `smart_scene_finder` عبر `rrf_fuse`) | `unified_search()`, `fuse_engine_rankings()`, و`GET /api/search` في `studio_gallery_server.py` |
| **`AutonomousPipeline/control_center.py`** | تسجيل مسارات `rescue_corrupt`, `close_non3d`, `legacy_audit` + `POST /api/dispatch-cancel/<track>` | `DISPATCH_JOBS`, `_run_dispatch_worker()`, `cancel_dispatch()` |
| **`AutonomousPipeline/tests/test_phase1_audit_and_search.py`** | اختبارات وحدة المرحلة 1 (14 اختباراً بدون GPU وبقواعد مؤقتة) | `TestPhase1AuditAndSearch` (`34/34` إجمالي) |

---

## سجل تاريخي — إضافات المرحلة 7 والمهام المؤجلة (`Stage 8 .venv_cu130 + Live Visual QA — 2026-12-06`)

| المكوّن والمسار | الوظيفة | الحالة المتحققة |
| :--- | :--- | :--- |
| **`Tools/ComfyUI/.venv_cu130`** | بيئة ComfyUI معزولة (`Python 3.11`, `PyTorch 2.14.1+cu130`, `nvcc 13.5.37` عبر حزم NVIDIA الرسمية داخل `nvidia\cu13`) مع إبقاء `Tools/ComfyUI\.venv` (`torch 2.7.1+cu128`) دون تعديل | **VERIFIED (`RTX 5060 sm_120`)** — `custom_rasterizer_kernel.cp311-win_amd64.pyd` و`mesh_inpaint_processor.cp311-win_amd64.pyd` مُجمّعان ومُختبران حياً (`HIT_PIXELS=496`, `VRAM=0.0 MB` بعد التفريغ) |
| **`AutonomousPipeline/tools/cross_portal_workflows.py` + `vision_qa_client.py`** | ربط الفحص البصري المحلي (`qwen35-08b-vision:latest` عبر Ollama `/api/chat`, `think=False, format='json'`) مع `attach_visual_qa_result()` تحت `gpu_guard` | **VERIFIED LIVE (`4.51s`, 9/9 schema valid, `3461→3460 MiB` clean unload)** |
| **حزم Unity الاختيارية (`Convai SDK`, `Ultimate Preview`)** | فحص الذاكرة المخبئية المحلية (`%AppData%\Unity\Asset Store-5.x`, `%LocalAppData%\Unity\cache`, `Assets\06_Engine_Packages_Tools`, `00_Inbox_Downloads`) | **MISSING LOCALLY (`0 matches`)** — تتطلب تنزيلاً يدوياً من Unity Asset Store / Convai GitHub |

---

## سجل تاريخي — المرحلة 8 (`Infrastructure Verification, Four-Portal & Antigravity Inventory, Gameplay Audit — 2026-12-06`)

- **البوابات الأربع (جرد حي دون تعديل):**
  - **Blender `5.3.0` (`Python 3.13.13`):** `8` إضافات مفعّلة فعلياً (`bl_pkg`, `cycles`, `io_anim_bvh`, `io_curve_svg`, `io_mesh_uv_layout`, `io_scene_fbx`, `io_scene_gltf2`, `pose_library`) + `7` إضافات على القرص غير مفعّلة افتراضياً (`blenderwright`, `Mat-Baker`, `open_painter`, `stablegen`, `camera_shakify`, `dynamic_parent`, `wiggle_2.py`) + `4` عمال headless.
  - **ComfyUI (`8188`):** `.venv` (`torch 2.7.1+cu128` محفوظ) + `.venv_cu130` (`torch 2.14.1+cu130`, `nvcc 13.5.37`, `custom_rasterizer_kernel` + `mesh_inpaint_processor` مُختبران حياً على `RTX 5060 sm_120`). `ComfyUI-Hunyuan3d-2-1` متحقق؛ `ComfyUI-Manager` و`ComfyUI-MVAdapter` مثبتان غير متحققين؛ `0` نماذج 2D diffusion في `models/checkpoints|loras|vae|controlnet`.
  - **Unity `6000.6.10f1` (`UnityAssetLab`):** `Cinemachine 6.6.0`, `Timeline 6.6.0`, `Splines 2.9.2`, `InputSystem 1.20.1`, `AI Navigation 2.0.10`, `ProBuilder 6.1.3`, `URP 17.6.0`, `glTFast 6.10.1`, `Test Framework 1.8.0`, و`10` وحدات Unity MCP، بالإضافة إلى الحزم الخمس المثبتة (`Animation Rigging 6.6.0`, `VFX Graph 17.6.0`, `Behavior 1.0.17`, `Terrain Tools 5.3.4`, `Addressables 2.11.2`).

---

## سجل تاريخي — المرحلة 10 (`2026-12-07`)

| المكوّن والمسار | الوظيفة | الحالة المتحققة |
| :--- | :--- | :--- |
| **`AutonomousPipeline/studio_dashboard_ui.py`** | الواجهة الرسمية الموحّدة (`http://127.0.0.1:8787/`) — 4 صفحات عربية (`الترميم`، `التوليد والذكاء`، `قوالب ComfyUI التفاعلية`، `الخدمات وMCP`) مع نافذة تنفيذ مدمجة، عدّاد زمني حقيقي، اختيار النموذج وإحصائياته، ومقارنة (قبل / بعد)، ومعاينة 3D مرتبطة بسياق الأصل مع نصوص عربية وإعادة محاولة تحميل مكتبة العرض | **مصدر الواجهة محدث؛ الخادم الحي ما زال يعرض نصوصًا مخزنة من نسخة أقدم حتى إعادة تشغيله** |
| **`AutonomousPipeline/tools/studio_job_runner.py`** | محرك تشغيل المهام بالخلفية مع تتبع التقدم الحقيقي (`SDXL Turbo`, `Hunyuan3D-2.1 PBR`, `Blender Cleanup/Smooth/Smart UV`, `Blender LOD+UCX + gltf-transform`, `URP MaskMap`, `Auto-Rigify`, `F3D Preview`, `LocalAI`) | **VERIFIED LIVE** |
| **`AutonomousPipeline/tools/studio_repair_engine.py`** | الفاحص الهندسي العميق لملفات `GLB` (`_inspect_glb_deep` + توصية LocalAI)، نظام الاعتماد الصريح (`approve_staged_job` / `discard_staged_job` مع `_studio_backup/`), سجل النماذج (`/api/models/catalog`), ومحرّك معاينات قوالب ComfyUI (`274/274` منها `95` تفاعلية) | **VERIFIED LIVE (`exit 0`)** |
| **`AutonomousPipeline/tools/studio_registry.py`** & **`resource_orchestrator.py`** & **`game_asset_prep_worker.py`** | سجل الخدمات والقدرات، حارس الموارد (VRAM/RAM)، وعامل تجهيز مجسمات الألعاب ودمج `URP MaskMap`، وتصنيف النتائج غير الناجحة جزئياً كـ `job_partial` مع الاحتفاظ بنتيجة العمل وملخص عدّادات الأصول الناجحة والفاشلة في Strict Relink | **VERIFIED (`13/13` unit tests OK at Phase 10)** |
| **`Tools/LocalAI/local-ai.exe`** (`v5.2.0`, port `8080`) | خادم الاستدلال المحلي على الرام (`windows-llama-cpp` + `qwen2.5-1.5b-instruct-q4_k_m.gguf`) مربوط كمزود أول (`localai_ram`) في `hybrid_gateway.py` (`8788`) | **VERIFIED LIVE (`200 OK` Arabic reply)** |
  - **Visual Studio 2026 (`18.12.12412.261`):** `.NET SDK 11.0.100`, `MSBuild 18.12.3`, `MSVC 14.52.37025`, `39` امتداداً (تشمل `VS Tools for Unity`, `HLSL Tools`, `UnityShaderSupport`, `MCP AI Server`).
- **جرد Antigravity (قراءة فقط):** `14` خادم MCP (`13` مفعّل، `docker` معطّل)، `16` إضافة (`context7` و`superpowers` مفعّلتان؛ `14` معطّلة أبرزها `unity 0.1.10-beta` و`egm`)، `22` مهارة مستخدم عامة + `16` مهارة مدمجة.
- **القرار النهائي:** `CONDITIONALLY_READY` لبناء معمارية المرحلة 8 (Stage 2) عند تفويض المستخدم.

---

## سجل تاريخي — التوحيد المعماري والترقية المحكومة (`Unified Studio Consolidation — 2026-12-06`)

- **الأداة الإضافية الجديدة:** `AutonomousPipeline/tools/game_asset_prep_worker.py` (`LOD0/LOD1/LOD2` للمجسمات الثابتة، مصادمات `UCX_` محدبة، فحص محاور العجلات والتحويلات، حزم `URP MaskMap` على CPU بدون تبعيات خارجية، تصدير مرحلي `.glb`/`.fbx` تحت `gpu_guard`) مع اختبارات `tests/test_phase8_game_asset_prep_worker.py` (`3/3 OK`).
- **منسّق الموارد الهجين (`resource_orchestrator.py`):** `AutonomousPipeline/tools/resource_orchestrator.py` مبني فوق `gpu_guard.py` (دون قفل منافس) لفحص VRAM وRAM الحيين وحالات `WAITING_FOR_USER_APPROVAL_TO_CLOSE_APPS` و`EXTERNAL_SERVER_ONLY` و`LICENSE_REVIEW_REQUIRED` مع تسجيل قياسات JSONL واختبارات `tests/test_phase9_resource_orchestrator.py` (`4/4 OK`). يمكن للـ workload تصنيف نتيجة جزئية لتسجيل `job_partial` وإرجاع تفاصيلها دون الإبلاغ عن نجاح كامل؛ وفي Strict Relink تبقى تحديثات الأصول الناجحة محفوظة ويعيد الملخص عدّادات `passed`/`failed`.
- **لوحة التحكم الموحدة وسجل الخدمات (`studio_registry.py` + `control_center.py /unified`):** `AutonomousPipeline/tools/studio_registry.py` (فصل `7800` Unity MCP و`7801` Unity CLI و`AI Game Developer Cloud Relay`، جرد حقيقي لعقد وملفات ComfyUI، 12 حالة قياسية للأدوات، وخطة طابور الـ 975 بالقراءة فقط) مدمجة في لوحة التحكم الموحدة على `http://127.0.0.1:8787/unified` بسبعة أقسام (`Overview`, `Asset Library`, `Generation Center`, `Production Pipeline`, `Resource Center`, `Services & Ports`, `System Admin`) مع اختبارات `tests/test_phase10_unified_studio.py` (`5/5 OK`).
- **عقدة `ComfyUI-GGUF` (Apache 2.0):** مثبّتة في `Tools/ComfyUI/custom_nodes/ComfyUI-GGUF` دون تنزيل أوزان ضخمة، ووثيقة الإغلاق المعماري محفوظة في `docs/_archive_docs/architecture/STUDIO_BACKBONE_FINALIZATION.md`.
- **ترقيات Blender 5.3 المعتمدة:** تفعيل `rigify` و`node_wrangler` وتثبيت الإضافات الرسمية `cell_fracture`, `mio3_uv`, `bool_tool`, `sapling_tree_gen`, `mpfb` (CC0) من `extensions.blender.org` (جميعها متحققة `(True, True)`).
- **سلسلة ضغط وتحسين GLB المعزولة (`Tools/gltf-pipeline`):** تثبيت `@gltf-transform/cli 4.5.1` + `meshoptimizer` (MIT) مع تحقق حي (`68.9%` ضغط `EXT_meshopt_compression` خلال `7ms` متوافق مع `Unity glTFast 6.10.1`).
- **الحجر العكسي:** نقل `antigravity_blender_link.py` المتجاوز إلى `AutonomousPipeline/_quarantine_noncompliant/superseded_helpers/` مع سجل النسخة الاحتياطية في `docs/_archive_docs/architecture/SAFE_CLEANUP_MANIFEST.md`.
- **أرشيف القرارات والتقارير التاريخية:** تقارير `UNIFIED_CAPABILITY_REGISTRY.md`, `UNIFIED_STUDIO_ARCHITECTURE.md`, `TOOL_CONSOLIDATION_DECISIONS.md`, `GAMEPLAY_ENGINEERING_ROADMAP.md`, `SAFE_CLEANUP_MANIFEST.md`, `COMFYUI_ENVIRONMENT_CUTOVER_PLAN.md`, `GLOBAL_TOOL_SELECTION_REPORT.md`, `ASSET_LIBRARY_AUDIT_AND_STRATEGY.md` محفوظة في `docs/_archive_docs/architecture/`؛ لا تُستخدم بديلاً عن المراجع المعتمدة أعلاه.


### 2026-12-12 - Approved LOD bundle handoff and Unity importer integration

- Added AutonomousPipeline/tools/unity_lod_bundle.py. It selects only the newest explicitly approved mesh_optimize job for the matching asset, validates job-local file paths and metadata references, and copies prep GLB + metadata + per-LOD GLBs without overwriting different existing files. Gallery /api/export-unity now prefers this approved bundle and retains the legacy game-ready/source fallback only when no approved bundle exists.
- UnityAssetLab/Assets/Editor/StudioAutoPrefabImporter.cs now consumes the bundle under Assets/StudioImport, creates a real LODGroup and convex UCX MeshColliders, validates contiguous levels/mesh sets/thresholds and the 255-triangle convex limit, and preserves unmarked or differently sourced prefabs.
- Sandbox Unity 6000.6.10f1 verification on 2026-12-12: one LODGroup, three levels, two renderers per level, two convex colliders (184/92 triangles), approximately 0.000244 m collider/LOD0 bounds delta. Fresh Play Mode evidence confirms automatic LOD selection at all levels and visually distinct LOD images.
- The fixture is synthetic (icosphere Chassis, cylinder Wheel_FL); no real approved production bundle has yet been exported or imported. See docs/research/UNITY_LOD_IMPORTER_INTEGRATION.md.
- Helper tests: 6 passed. Broader integration group: 155 passed, 2 skipped. Phase 8 + Phase 9: 33 passed. Batch Studio Factory safety + launcher identity: 21 passed.

### 2026-12-08 - Game asset prep fixture follow-up
- The worker preserves an original static LOD0 GLB when `generate_lods=False`, resolves UCX reconstruction by the imported source mesh name, and exports rigged meshes with their armatures without decimation.
- Current verified coverage: Phase 8 `6/6` (including Blender temporary fixtures); Phase 9 `4/4`.
- Superseded by the 2026-12-12 importer integration above: StudioAutoPrefabImporter now consumes the metadata sidecar and constructs LODGroup + UCX colliders. Production-asset acceptance remains pending.


### 2026-12-08 - Unity LOD handoff trace

- Historical baseline (superseded 2026-12-12): start_mesh_optimize_job exposed the prep GLB, separate per-LOD GLBs and metadata, while /api/export-unity copied only a single game-ready GLB. The route now selects the latest explicitly approved mesh_optimize bundle and copies all importer-required files.
- The importer now groups the sidecar-referenced GLBs into one LODGroup prefab and adds validated convex UCX MeshColliders. Current imported production folders still contain no approved LOD bundle; the existing `magnum 44_obj.prefab` remains untouched.
- Historical note: the original trace was read-only. Since then, the UnityAssetLab importer file has been added as untracked work in its nested repository (which still has no commit/valid HEAD and contains pre-existing staged files). No commit or push was made; preserve its staged and untracked state.
- Next acceptance work: export one explicitly approved production mesh_optimize job through /api/export-unity into a staging import folder; verify the copied bundle and the real model's materials, scale, silhouette and UCX bounds. Keep existing production imports and source assets unchanged until that review passes.


### 2026-12-08 - Isolated Unity LOD importer verification

- Created `Sandbox/LODGroup_UnityAssetLab_Validation` as a separate Unity 6000.6.10f1 project, using the local glTFast 6.14.1 package cache and generated Blender-only fixtures. `UnityAssetLab` was not opened or modified.
- Historical 2026-12-08 result: the then-current importer produced no LODGroup. Superseded by the 2026-12-12 importer run, which generated and runtime-verified a three-level LODGroup prefab with two convex colliders. Keep the old report as evidence of the original integration gap.
- Historical evidence: `Logs/lod_import_verification.json` and `lod_import_verification.log` record the original integration gap. Current acceptance evidence is `Logs/lod_group_importer_verification.json` plus `Logs/lod_runtime_selection_verification.json`, both refreshed 2026-12-12.

### 2026-12-08 - Unity LODGroup sandbox prototype (runtime pending)

- Historical prototype: `StudioLODGroupPrototype.cs` was used to validate the concept, then backed up to `_parallel_research/hunyuan_license_review/code_backups/StudioLODGroupPrototype.legacy.cs` and removed from the active Sandbox Assets/Editor folder after the real StudioAutoPrefabImporter integration passed.
- The old prototype fixture assertions were superseded by the 2026-12-12 Unity importer and Play Mode reports. Current evidence is recorded in `docs/research/UNITY_LOD_IMPORTER_INTEGRATION.md` and Sandbox Logs/lod_group_importer_verification.json + lod_runtime_selection_verification.json.
- Do not restore the legacy prototype; its source is preserved under `_parallel_research/hunyuan_license_review/code_backups/`. The active implementation is `UnityAssetLab/Assets/Editor/StudioAutoPrefabImporter.cs`, verified in the Sandbox fixture on 2026-12-12.
- The production importer preserves each UCX node's local parent transform chain; the 2026-12-12 sandbox runtime verification now covers the generated collider hierarchy and LOD switching.
- Binary GLB geometry inspection of the pre-fix fixture confirmed exact world-space bounds between each UCX node and its LOD0 mesh, plus decreasing LOD triangles (`Chassis: 320/160/80`, `Wheel_FL: 92/46/23`). It found `UCX_Chassis` had `639` triangles and `UCX_Wheel_FL` `182`; Unity 6000.6 limits convex MeshColliders to `255`. Root-cause inspection found the worker ran `bmesh.ops.convex_hull` over the full source BMesh, retaining source faces alongside hull faces. The worker now builds the hull from a vertex-only point cloud, removes interior points, preserves axis extrema during Decimate reduction to a `220`-triangle target, and reports collider triangle counts. A regression assertion now checks the actual exported default and LOD-disabled GLBs against Unity's `255` cap. Blender 5.3 test_06 subsequently passed independently on 2026-12-12 and is included in the 33-passed Phase 8 + Phase 9 run.
- **2026-12-08 (12:15) CPU Hardening & Validator:** Added `validate_prep_bundle()` (pure-CPU GLB/metadata validator with explicit `visual_lod_switching_verified=False`), `geom_unused` + `len(bm.faces)<4` + `0 < candidate_triangles` guards, `removeprefix("UCX_")`, and `bounds_max_delta` reporting in `game_asset_prep_worker.py`, plus `6` CPU regression tests (`test_07`–`test_12`; `11/11` CPU tests passed, `test_06` skipped per no-Blender rule). This was a pre-fix historical finding (`UCX_Chassis=639>255`); the worker's Blender 5.3 test_06 passed on 2026-12-12 and the current Unity importer fixture verifies convex collider counts of 184/92 triangles.
- **2026-12-08 (12:25) Multi-Mesh No-Colliders Fix & Full Edge-Case Coverage:** Fixed `generate_colliders=False` multi-mesh export in `game_asset_prep_worker.py` to combine all `level==0` LOD0 meshes into `{stem}_prep.glb` and fail explicitly on `missing_lod0_files`; expanded `validate_prep_bundle()` for multi-UCX union AABB, non-finite/missing bounds (`unverified_checks`), LOD gaps/mesh consistency, referenced file checks, and explicit `bounds_tolerance_policy`. Verified `17/17` CPU-only Phase 8 tests (`test_01`–`test_05`, `test_07`–`test_18`, `0.081s`, `test_06` skipped — zero Blender/Unity/GPU); Sandbox and `UnityAssetLab` untouched.

### External Asset Catalogs (2026-12-11)
- `AutonomousPipeline/vendor/assethub/` — FFloriani/assethub MCP server (MIT, Node.js). Tools: search (9 sites), details, download, sources, history, gallery, spend tracking. Configured in `config.json` → `mcp_servers.assethub` (toolsets: search,details,sources,history).
- `AutonomousPipeline/vendor/cc0-asset-index/` — CC0 Asset Index (CC0/public domain, Python CLI). ~2,500 assets (Poly Haven, Kenney, Quaternius). Configured in `config.json` → `mcp_servers.cc0_asset_index` (type: cli_tool).
- `AutonomousPipeline/tools/external_asset_catalog.py` — Unified search facade across assethub + cc0-asset-index + local DB.
- `AutonomousPipeline/tests/test_external_asset_catalog.py` — Tests for external catalog search and integration.
