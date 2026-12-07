# Roadmap, Templates & Sandbox Registry (`ROADMAP_AND_TEMPLATES.md`)

المرجع الموحد لأولويات التطوير النشطة، قوالب بناء الوحدات والوكلاء الجدد، وبنك الأفكار والعزل في `G:\Games-dev`.

---

## 1. الثوابت المعمارية المحمية (Immutable Core Invariants)
1. بيئة `AutonomousPipeline\.venv` تبقى Python `3.11` مع `google-antigravity>=0.1.24` و`protobuf>=7.35`.
2. بيئة `Tools\ComfyUI\.venv` تبقى Python `3.11` مع `torch==2.7.1+cu128` لتوافق عجلات C++ (`custom_rasterizer`, `mesh_inpaint_processor`).
3. `Assets\_Pipeline\qa_contracts.py` يبقى وحدة عقود أحادية الاتجاه لتعبيرات QA (صفر استيراد دائري).
4. `AutonomousPipeline\workflows\studio_cycle.py` يبقى مفصولاً عن `autonomous_studio_daemon.py` المعزول.
5. مجموعة اختبارات `AutonomousPipeline\tests\` (حالياً `20/20`) يجب أن تبقى خضراء (`exit code 0`) بعد أي تعديل.

---

## 2. أولويات التطوير وبوابات الإنجاز (Roadmap & Gates)

| البوابة / المرحلة | الحالة | النطاق |
| :--- | :---: | :--- |
| **Gate 1 — الأساس والتدفق الآمن** | مكتمل | `knowledge.db` (WAL)، `studio_core.py`، `undo_ledger.py`، `perceptual_dedup.py`، `watchdog_inbox.py`. |
| **Gate 2 — المصنع ثلاثي الأبعاد والمعرض** | مكتمل | `blender_factory_worker.py` (حفظ الخامات + عظام 17-bone + GLB)، `GALLERY.html` v5 (`<model-viewer>` WebP + `Online3DViewer`)، `control_center.py` (`8787`). |
| **Gate 3 — الذكاء الهجين والبحث الدلالي** | مكتمل | `hybrid_gateway.py` (`8788`)، `SigLIP 2` (`1,819` 3D)، `CLAP` (`453` صوت)، `txtai + FAISS` (`3,131` أصل). |
| **Gate 4 — الإكساء التوليدي والتصدير لـ Unity** | مكتمل | `ComfyUI-Hunyuan3d-2-1` (`8188`) + `/api/hunyuan-paint`، `xatlas` + `/api/remesh-uv`، `glTFast 6.10.1` + `StudioAutoPrefabImporter.cs`. |
| **Gate 5 — التحسينات المؤجلة (Next)** | قيد الانتظار | إكساء قائمة `needs_hunyuan_paint_queue.json` تدريجياً بـ `Hunyuan3D-2.1 Paint`، تفعيل قوالب `Image→3D` و`4x Upscale` في ComfyUI، وتفعيل مسار `Unity Editor (7800)` الحي. |

---

## 3. قالب التوسع وإضافة مسار أو وكيل محطة جديد (`SDK Station Template`)

عند إضافة مسار مؤجل (مثل `Unity 7800`) أو فريق محطات جديد:
1. **تجربة في `Sandbox/` (`L0_Sandbox`):** أنشئ `Sandbox\[FeatureName][TargetProject][Prototype]\` وسجلها في القسم 4 أدناه.
2. **اختبار TDD فاشل أولاً (`L1_Validated`):** أضف اختبارات في `AutonomousPipeline/tests/` قبل كود الإنتاج.
3. **نمط المحطة المستقلة (`L2_Integrated`):**
   - قسّم المهام الثقيلة إلى محطات خفيفة (`≤5` toolsets لكل محطة) بتعريف `STATION_SPECS` (شخصية + `toolsets` + `tools` + `skills_paths`).
   - وجّه الاستدعاءات عبر `http://127.0.0.1:8788/v1` (مع بديل `11434`).
   - أضف قاعدة `verification-before-completion` الحرفية في تعليمات النظام، وسجّل الوكيل في `AutonomousPipeline/config.json` و`agents/subagents.py`.
4. **التحقق والترقية (`L3_Production`):**
   - شغّل `unittest discover` + `supervisor.py --once --no-llm` (`exit code 0`).
   - حدّث `SYSTEM_TOOLS_INDEX.md` و`CHANGELOG.md` و`docs/memory/MAIN_AGENT_LOG.md`.

### بنية المجلد القياسية لأي مشروع فرعي جديد (`Master Template`)
```text
<ProjectName>/
├── scripts/   # نقاط التشغيل
├── tools/     # أدوات الوكلاء بمخططات صريحة
├── tests/     # اختبارات TDD
└── config/    # config.json و .env.example (بدون أسرار)
```

---

## 4. بنك الأفكار والعزل (Sandbox Idea Bank & Quarantine)

### تجارب مؤجلة / مقترحة (`Sandbox`)
- **`[AutoRetarget][UnityAssetLab][Planned]`:** إعادة توجيه حركات Mixamo الـ 543 تلقائياً إلى الشخصيات المستوردة بـ `glTFast` عبر `Unity-MCP (7800)`.
- **`[GalleryTemplateSplit][AssetsPipeline][Idea]`:** فصل قوالب HTML/CSS/JS خارج `layer3_build_studio_gallery.py` لتحسين الصيانة.
- **`[BatchHunyuanPaint][AutonomousPipeline][Queued]`:** تشغيل ليلي مجدول لقائمة `logs/needs_hunyuan_paint_queue.json` مع تفريغ VRAM تلقائي بعد كل مجسم.

### العناصر المعزولة (`Assets/_Pipeline/_quarantine_noncompliant/`)
- `autonomous_studio_daemon.py` — استُبدل بـ `AutonomousPipeline/supervisor.py` و`workflows/studio_cycle.py`.
- `hermes_lookdev_swarm.py` — استُبدل بـ `AutonomousPipeline/run_3d_team.py` و`tools/blender_factory_worker.py`.
- `studio_5h_worker.py` — استُبدل بـ `AutonomousPipeline/tools/batch_studio_factory.py`.
