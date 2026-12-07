# Architecture, Governance & Domain Glossary (`ARCHITECTURE_AND_GOVERNANCE.md`)

المرجع الموحد للمعمارية، سياسة الذكاء الهجين وحدود العتاد، حوكمة الأمان، مراحل النضج، ومعجم المصطلحات لـ `G:\Games-dev`.

---

## 1. معمارية المسارات الثلاثة (Three-Track Architecture)

1. **Track 1 — Sandbox & R&D Hub (`G:\Games-dev\Sandbox\`):**
   - عزل التجارب والنماذج الأولية عن خطوط الإنتاج.
   - **قاعدة التسمية الثلاثية الإلزامية:** `[ExperimentOrFeature][TargetProject][CategoryOrStage]` (مثال: `[AutoRetarget][UnityAssetLab][Prototype]`).
2. **Track 2 — Standardized Module Layout:**
   - كل وحدة/مشروع فرعي جديد يتبع البنية الموحدة: `scripts/` (نقاط الدخول)، `tools/` (أدوات الوكلاء)، `tests/` (اختبارات TDD)، `config/` (إعدادات بلا أسرار)، `docs/` (عقود فنية عند الضرورة فقط).
3. **Track 3 — Lifecycle & Automated Auditors:**
   - التدقيق الآلي عبر `AutonomousPipeline/tools/arch_audit.py` و`tests/test_arch_audit.py` و`tools/compliance_gate.py` لضمان انعدام الدورات الاستيرادية (zero import cycles) والملفات الوهمية (zero stubs) وعزل السكربتات غير الممتثلة في `_quarantine_noncompliant/`.

### مراحل نضج الوحدات (Lifecycle Stages)

| المرحلة | الموقع | شرط الدخول | بوابة التحقق الآلي |
| :--- | :--- | :--- | :--- |
| **`L0_Sandbox`** | `Sandbox\[Exp][Target][Stage]\` | مسجلة في `ROADMAP_AND_TEMPLATES.md` بالتسمية الثلاثية | فحص التسمية والعزل |
| **`L1_Validated`** | `Sandbox\` | نموذج أولي يعمل + اختبار وحدة واحد على الأقل | `unittest` (`exit 0`) |
| **`L2_Integrated`** | `AutonomousPipeline/` أو `UnityAssetLab/` | متوافقة مع البنية الموحدة + صفر دورات استيرادية | `test_arch_audit.py` + `compliance_gate.py` |
| **`L3_Production`** | وقت التشغيل (`supervisor.py`, `control_center.py`) | مسجلة في `config.json` وموثقة في `SYSTEM_TOOLS_INDEX.md` و`CHANGELOG.md` | `supervisor.py --once --no-llm` (`exit 0`) |

---

## 2. حدود العتاد المقاسة وسياسة الذكاء الهجين (`RTX 5060 8GB`)

| المورد | القيمة الفعلية المقاسة | القيد التشغيلي الصارم |
| :--- | :--- | :--- |
| **GPU** | `NVIDIA GeForce RTX 5060` (`8 GB VRAM`, Blackwell `sm_120`, `PyTorch 2.7.1+cu128`) | مهمة GPU واحدة فقط في كل لحظة (`OLLAMA_MAX_LOADED_MODELS=1`). ممنوع التوازي بين `Blender` و`ComfyUI` و`Ollama GPU` (يُفرض عبر `Assets\_Pipeline\gpu.lock` و`_GPU_JOB_LOCK` و`POST /free` على ComfyUI). |
| **RAM** | `31.7 GB` | النماذج المحلية الثقيلة تُفرّغ تلقائياً (`KEEP_ALIVE=3m`) ولا تُشغّل بالتوازي مع دفعات Blender المتعددة. |
| **CPU** | `24 Cores` | مخصص للعمليات الدفعية الخفيفة، فهرسة `FTS5`، `xatlas`، والمراقبة (`watchdog_inbox`). |
| **Unity Editor** | `Unity 6000.6.10f1` (`port 7800`) | يبقى متوقفاً أثناء مهام Blender/GPU الثقيلة. |

### سياسة التوجيه الهجين (`hybrid_gateway.py` + `ai_router.py`)
- **البوابة المحلية (`http://127.0.0.1:8788/v1`):** توجّه طلبات الوكلاء إلى `Ollama (11434)` (`ministral-8b-16k:latest` / `qwen3-8b-16k:latest`) كمسار أساسي محلي عندما يكون الـ GPU متاحاً، مع تناوب سحابي محمي بـ `15s cooldown` و`10m circuit breaker`.
- **الرؤية والتصنيف المحلي:**
  - `qwen35-08b-vision:latest` (`format="json", think=False`): فحص جودة رندر الـ 3D.
  - `google/siglip2-base-patch16-224` (CUDA): تصنيف صور الـ 3D وتصحيح الأوسمة.
  - `laion/clap-htsat-unfused` (CUDA + `librosa 48kHz`): تصنيف الصوتيات.
  - `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (`txtai + FAISS`): البحث الدلالي متعدد اللغات.
  - `tencent/Hunyuan3D-2.1 (hunyuan3d-paintpbr-v2-1)` + `facebook/dinov2-giant`: إكساء 3D PBR بزاوية 360° عبر `ComfyUI (8188 --lowvram)`.

---

## 3. ميثاق الحوكمة والأمان (Governance & Security)

- **قفل قاعدة البيانات (`knowledge.db`):** وضع SQLite `WAL` + `busy_timeout=5000`. القراءات بـ `?mode=ro` والكتابات عبر `studio_core.get_db_connection()`.
- **حماية الملفات الأصلية:** ممنوع الكتابة فوق ملفات `.fbx/.blend/.obj/.glb` الأصلية (تُنتج نسخ مشتقة مثل `*_game_ready.glb` أو `*_hy3d_painted.glb` أو `*_xatlas_opt.glb`). ممنوع لمس `*.crdownload` أو `manual_user_locked=1`.
- **حماية جودة الخامات (`5/5 Quality Gate`):** الحفاظ على الخامات الأصلية المدمجة أولاً عبر `find_missing_files`؛ ممنوع طلاء المجسمات غير المكسوة بخامات PBR عشوائية؛ تُحال المجسمات التي بلا خامات إلى `Hunyuan3D-2.1 Paint`.
- **إطار جودة الأصول الاحترافية (`Phase 3 — quality_framework.py`):** فصل وجود الملف واكتمال المعالجة عن القبول الاحترافي عبر 13 ملف قبول مُرقّم (`v3.0.0`)، فحوصات حتمية (`PASS`/`FAIL`/`ERROR`/`NEEDS_REVIEW`/`NOT_APPLICABLE`)، حدود صريحة للرؤية والمراجعة البشرية (`needs_manual_review`)، وحظر تجاوز الفشل الحتمي الحرج برأي نموذج بصري.
- **حماية الأسرار والحقن:** ممنوع لصق أي مفاتيح API في التوثيق أو الكود (تُقرأ ديناميكياً من ملفات `.env` المحلية فقط). طبقة `PromptGuardLayer` في `ai_router.py` تحمي تصنيف الأصول الواردة من حقن الأوامر.
- **التنفيذ المسموح (`Allowlist`):** `AutonomousPipeline` لا يستدعي إلا السكربتات المدرجة في `config.json -> workflows.allowed_legacy_scripts`.
- **بوابة القبول (`compliance_gate.py`):** تفشل مغلقاً (`fail-closed`) عند بدء التشغيل إذا غابت قاعدة `verification-before-completion` عن أي وكيل نشط.

---

## 4. المعجم الموحد للمشروع (Domain Glossary)

- **Asset:** أي أصل 2D أو 3D أو خامة PBR أو صوت أو حركة أو حزمة محرك مخزّن في `G:\Games-dev\Assets` ومفهرس في `knowledge.db`.
- **Track:** مسار الإنتاج الوظيفي للأصل (`3D_CHARACTER`, `3D_ASSET`, `PBR_TEXTURE`, `AUDIO`, `2D_ASSET`, `ANIMATION`, `PACKAGE_TOOL`).
- **Readiness Score:** تقييم الجاهزية (`0` إلى `5`) في `knowledge.db` (`5/5` جاهز للإنتاج، `4/5` أولوية تجهيز `Near4`، `≤3/5` يحتاج معالجة/فرز).
- **Supervisor:** المنسق الرئيسي بـ `google-antigravity 0.1.24` (`AutonomousPipeline/supervisor.py`).
- **Subagent / Station Agent:** وكيل محدود الصلاحيات والنطاق يعمل تحت قائمة أدوات صريحة ومهارات محددة.
- **Control Center:** لوحة القيادة المحلية (`http://127.0.0.1:8787/`, `control_center.py`).
- **GPU Lock:** قفل الاستبعاد المتبادل المتحقق بالـ PID (`Assets\_Pipeline\gpu.lock`).
- **Memory Record:** سجل منظم في `docs/memory/` يفصل بين الحقائق (`Semantic`) والأحداث (`Episodic`) والوصفات (`Procedural`).
