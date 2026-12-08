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
- **قرار المزودين — الاحتفاظ بكليهما لأسباب وظيفية لا لتوفر الأوزان:** `Ollama (11434)` هو خدمة الاستدلال المباشرة الافتراضية لتطبيقات LLM القائمة، ويدعم استيراد GGUF/Safetensors من مسار خارجي عبر Modelfile. `LocalAI (8080)` منصة تعدد backends، تميّزها العملية هنا هي MCP server-side/agents وإمكانية تجربة backends speech/vision/media متنوعة. جدول التوافق مرجع عائلات وقدرات وليس إثباتاً أن كل backend أو تسريع يعمل على Windows/RTX 5060. جرد الأدوات يسجل LocalAI v5.2.0 وتجربة API ناجحة؛ حالة الخدمات متغيرة ويجب فحصها قبل التشغيل. لا نزيل أياً منهما قبل اختبار المقارنة.
- **استيراد الأوزان لا يحسم الاختيار:** المستخدم أفاد أن Ollama يشغّل ملف GGUF خارج مخزنه (`Hermes3.6-35B-A3B-Uncensored-Genesis-APEX-Mini.gguf`) بعد تحديث حديث؛ وثائق Ollama تدعم الاستيراد من مسار GGUF عبر `Modelfile` ثم `ollama create`. LocalAI لديه استيراد محلي و`ollama://` من السجل، لكن طريقة الملف/المجلد لا تضمن مشاركة الوزن في مكانه أو الحفاظ على إعدادات القالب والسياق. اختر المزود حسب قدرات الخدمة، لا حسب ملكية الملف.
- **البوابة المحلية (`http://127.0.0.1:8788/v1`):** نقطة توحيد تدعم LocalAI وOllama ومزودات أخرى؛ لا تعني أولوية ترتيب upstream وحدها أن provider/model مناسب للمهمة. اجعل provider/model صريحين لكل task، واجعل fallback مسجلاً لا صامتاً. MCP/agent loop في LocalAI يُستخدم فقط مع أدوات allowlisted وحدود iterations وموافقات الكتابة.
- **حدود الذاكرة:** RAM offload قد يتيح تحميل نموذج يتجاوز VRAM، لكنه ليس تحسناً مجانياً ولا دليلاً على سرعة/جودة؛ الحجم الفعلي، quantization، السياق/KV cache، RAM، latency واختبارات المهمة هي الحكم. لا تشغل Ollama GPU وLocalAI CUDA وComfyUI وBlender معاً؛ قفل GPU واحد.
- **الذاكرة والشخصية:** الـsystem prompt/الشخصية منفصلة عن ذاكرة طويلة الأمد. LocalAI saved agents وskills وcollections تساعد على تنظيم الجلسات والأدوات، لكنها لا تستبدل ذاكرة مشروع محكومة بصلاحيات واحتفاظ وتدقيق؛ تستمر الذاكرة في طبقة التطبيق/قاعدة البيانات.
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

---

## 5. منظومة البرامج والأدوات والإضافات (Inventory Snapshot)

هذا جرد تعريفي للمواقع والأدوار وحالة الأدلة، وليس إعلاناً بأن كل خدمة تعمل الآن. أُخذت حزم Unity ومجلدات الأدوات والإضافات على القرص في 2026-12-07؛ أما نتائج التشغيل المباشر الأقدم فتحمل تاريخها أدناه ولا تُعد تحققاً جديداً.

### 5.1 سلم الإثبات

استخدم هذه الحالات منفصلة في الفهرس والتقارير:

1. **`declared`** — مذكور في manifest أو config.
2. **`present`** — ملف/مجلد موجود على القرص.
3. **`integrated`** — يوجد مستدعٍ أو نقطة اتصال في الكود.
4. **`runtime verified`** — شُغّل فعلياً واختُبر في بيئته مع تسجيل النتيجة والتاريخ.
5. **`quality accepted`** — اجتاز قبولاً نوعياً مناسباً للمخرج؛ نجاح العملية أو ضغط الملف لا يثبت الجودة.

سجل `tool_capability_registry.py` نقطة اكتشاف فقط؛ لا تعتمد على `verified` فيه دون مراجعة تاريخ الدليل وتشغيل الاختبار المناسب. الفهرس الهندسي ومسارات كل أداة موجودة في [SYSTEM_TOOLS_INDEX.md](../SYSTEM_TOOLS_INDEX.md).

### 5.2 البرامج الأساسية، مواقعها واستخدامها المفضل

| البرنامج / الحزمة | الموقع أو نقطة الدخول | الاستخدام المقصود والارتباط المؤكد | الحدّ / ما يحتاج تحققاً |
| :--- | :--- | :--- | :--- |
| **AutonomousPipeline** | `AutonomousPipeline/`; بيئة `.venv` | الخدمات المحلية، لوحة التحكم، Gateway، المشرف، العمال، الاختبارات، واجهات المعرض والتصدير. | يعتمد التشغيل على البيئة المحلية والإعدادات؛ لا تكشف ملفات الأسرار أو تنسخها إلى التوثيق. |
| **Blender 5.3** | برنامج مثبت؛ العمال في `AutonomousPipeline/tools/` | تحرير/تجهيز الأصول، الخامات، UV، rigging، LOD/UCX ولقطات المعاينة. استخدمه للمخرجات المرحلية، لا للكتابة فوق المصدر. | GPU job واحد فقط؛ افحص الأبعاد وsilhouette والخامات والتصدير في المستهلك المستهدف. |
| **ComfyUI** | `Tools/ComfyUI/`; API محلي `8188`; عقد في `custom_nodes/` | workflows للتوليد والإكساء؛ المسار المتكامل في المكتبة هو `comfyui_hunyuan_paint.py`. آخر سجل: ComfyUI `0.47`، البيئة الأساسية `.venv` مع `torch 2.7.1+cu128`، وبيئة منفصلة `.venv_cu130` مع `torch 2.14.1+cu130`. | لا تُشغّل استدلال GPU بالتوازي مع Blender أو Ollama GPU. أرقام الإصدارات من تدقيق مؤرخ، والمجلدات لا تثبت جاهزية node أو workflow. |
| **UnityAssetLab** | `UnityAssetLab/`; الإصدار في `ProjectSettings/ProjectVersion.txt` هو `6000.6.10f1` | استيراد الأصول والتحقق من Prefab ومكان البناء المستقبلي للـ gameplay؛ `StudioAutoPrefabImporter.cs` يربط `Assets/StudioImport` بـ `Assets/StudioPrefabs`. | Unity Editor يبقى متوقفاً أثناء أعمال GPU/Blender. المشروع يحتوي تغييرات Git سابقة كبيرة؛ افحص حالته قبل أي تعديل. |
| **Visual Studio 2026 / MSBuild / .NET** | تثبيت Visual Studio؛ المسار البرمجي `cross_portal_workflows.py` | ترجمة وتشخيص C# وC++ وعمليات HLSL عند الحاجة؛ مسار التشخيص يعزل مخرجات البناء عن المشروع. | فُحصت 29 manifest داخل تثبيت VS و13 manifest للمستخدم؛ الأسماء والإصدارات أدناه دليل ملفات فقط، وليست حالة تمكين. |
| **LocalAI / Ollama / Hybrid Gateway** | `Tools/LocalAI/`، Ollama المحلي، `AutonomousPipeline/hybrid_gateway.py` (`8788`) | مزودو نماذج محليون/سحابيون؛ يستخدم كل مسار المزود المحدد في إعداداته. | لا تفترض مزوداً أو نموذجاً افتراضياً؛ Ollama GPU يخضع لقفل GPU. فحص الواجهة لا يثبت ملاءمة إجابة النموذج. |
| **gltf-transform / meshoptimizer** | `Tools/gltf-pipeline/`; مستدعى من `studio_job_runner.py` | ضغط GLB عبر `gltf-transform optimize --compress meshopt` في المسار المحدد. | قياس الحجم وحده ليس قبولاً؛ تحقق من سلامة الملف وخاماته وفتح Unity glTFast بعد التصدير. |
| **F3D** | executable خارجي؛ مستدعيات معاينة الأصول | معاينة/تصوير ملفات 3D دون تعديل الأصل. | لا يغني عن الفحص داخل Unity ولا يضمن دقة المواد أو الإضاءة النهائية. |
| **Game-Asset-Manager** | `Tools/Game-Asset-Manager/` | عارض/مدير اختياري يفتحه Gallery عبر `POST /api/open-tool`. | واجهة منفصلة، وليست محرك تجهيز أو جزءاً من قاعدة الأصول. |
| **Material Maker** | `Tools/material-maker/` | تأليف مواد procedural عند فتح التطبيق. | وجود المصدر لا يثبت تكاملاً آلياً مع مسار تجهيز المكتبة. |
| **أدوات مرشحة إضافية** | مجلدات `Tools/AutoRemesher`, `AutoTPose`, `UniRig`, `stable-fast-3d`, `procedural-music-generator`, `StableGen`, `Mat-Baker`, `open_painter` | مصادر لأعمال remesh/pose/rigging/3D/audio/material حسب الأداة. | وجود المجلد لا يثبت تثبيت المتطلبات أو ربطها أو ملاءمتها للإنتاج؛ اعتمد على سجل اختبارات لكل مسار. |

#### Visual Studio VSIX manifests (قراءة أسماء وإصدارات فقط)

العدّ بحسب المصدر: **29** manifest داخل مجلد Visual Studio (27 باسم عرض قابل للقراءة)، و**13** manifest تحت ملف المستخدم. قد تتكرر إضافات بين المصدرين؛ لا تُفسر الأعداد على أنها إضافات فريدة أو مفعّلة.

- **تثبيت Visual Studio:** MSTest V2 Templates `17.3.2.2451602`; MSTest V2 Templates for Visual Basic `17.3.2.2451602`; GitHub Copilot testing `0.4.2719.39452`; GitHub Copilot Build Analyzer `0.4.2719.39452`; Visual Studio Cache Service `18.12.1604.17299`; .NET Aspire Tools `18.12.31.40437`; CodeSenseFramework `1.0`; Microsoft Connected Services `18.12.32.10309`; GitHub Copilot `18.12.1621.32413`; VSCodeDebuggerHost `18.12.10923.1`; VS Debugger Brokered Services `18.3.0.2646101`; Graphics `1.0`; Visual Studio IntelliCode `2.2.3224.37509`; IntelliCode - C# `1.1.0.2437901`; C#/Visual Basic/F# project systems `18.12.31.40437`; Resource Explorer `17.13.1026.29748`; Template Engine `18.12.32.10309`; Associate Test Method to Work Item `1.0`; Visual Studio 2026 Tools for Unity `18.12.0.0`; WCF Web Service Reference `18.0.90708.0132`; Azure App Service Tools Common Components `18.12.32.10309`; JSON Tools `18.12.32.10309`; Web Tools Languages Shared `18.12.32.10309`; ASP.NET and Web Tools `18.12.32.10309`; AssemblyInfo Wizard `17.9.0.2357902`; Visual Studio Test Platform `18.12.0.2647913`; HLSL Tools `1.1.323`.
- **ملف المستخدم:** MCP AI Server `2.8.5`; UnityShaderSupport `1.1.0`; Google Antigravity `1.0.261116.0`; Unity Code Assist Lite `1.4.22`; Unity Debug Extension `1.0`; CodeMaid `12.0.300`; VisualSVN `8.6.0.58`; JetBrains ReSharper `263.0.20261123`; Unity ECS Snippets `1.3.1`; UnityItemTemplates `1.0.7`; Priset AI `1.0.0.42`; Visual Assist `10.9.2636.0`; AI Studio `3.1.0`.

### 5.3 إضافات Blender وعقد ComfyUI

**Blender — إضافات ومكونات ظاهرة على القرص** (الفهرسة لا تعني أنها مفعلة في جلسة Blender الحالية):

| الإضافة | دورها | الدليل / الحالة |
| :--- | :--- | :--- |
| `Rigify` و`Node Wrangler` | إنشاء/تعديل rigs وعقد المواد داخل Blender. | تقرير بوابة 2026-12-06 سجل تفعيلهما؛ لم يُعد فحص حالة التفعيل في جلسة Blender الحالية. |
| `Cell Fracture` (`blender_org.cell_fracture`) | توليد شظايا/تكسير هندسي. | موجودة ضمن مجلد `blender_org`؛ الفعالية الحالية غير معاد التحقق منها. |
| `Mio3 UV` (`blender_org.mio3_uv`) | تحرير وفرد UV. | موجودة على القرص؛ لا تخلطها مع `xatlas` المستخدم في مسار مستقل. |
| `Bool Tool` (`blender_org.bool_tool`) | عمليات Boolean للنمذجة الصلبة. | موجودة على القرص؛ الفعالية الحالية غير معاد التحقق منها. |
| `Sapling Tree Gen` (`blender_org.sapling_tree_gen`) | توليد أشجار/نباتات. | موجودة على القرص؛ الفعالية الحالية غير معاد التحقق منها. |
| `MPFB` (`blender_org.mpfb`) | إنشاء شخصية بشرية معيارية. | موجودة على القرص؛ راجع ترخيص الأداة والأصول الناتجة قبل النشر التجاري. |
| `blenderwright` | جسر MCP للتحكم التفاعلي في Blender. | المجلد موجود؛ تدقيق 2026-12-06 أبلغ عن 32 toolsets حية. |
| `StableGen`, `Mat-Baker`, `open_painter` | أدوات/إضافات Blender مرشحة للتوليد أو baking أو الرسم. | المصدر موجود تحت `Tools/`؛ لا تُعد مستدعاة آلياً في الإنتاج دون اختبار ربط صريح. |

آخر جرد Blender (2026-12-06) سجل الإضافات المدمجة المفعّلة: `bl_pkg`, `cycles`, `io_anim_bvh`, `io_curve_svg`, `io_mesh_uv_layout`, `io_scene_fbx`, `io_scene_gltf2`, `pose_library`. وسجل على القرص دون تفعيل افتراضي: `blenderwright`, `Mat-Baker`, `open_painter`, `stablegen`, `camera_shakify`, `dynamic_parent`, `wiggle_2.py`. هذه حالة تاريخية ولا تصف تمكين جلسة Blender الحالية.

**ComfyUI — مجلدات عقد مخصصة موجودة تحت `Tools/ComfyUI/custom_nodes/`:**

| العقدة | الدور / الارتباط | الحالة |
| :--- | :--- | :--- |
| `ComfyUI-Hunyuan3d-2-1` | عقد `Hunyuan3D-2.1` المستخدمة في workflow الإكساء من المكتبة. | المسار مدمج في `comfyui_hunyuan_paint.py`؛ كل تشغيل يتطلب فحص خدمة ComfyUI والعقد الحية. |
| `ComfyUI-Manager` | إدارة عقد ComfyUI. | مجلد موجود؛ لا يفترض تشغيله أو جاهزيته من الوجود وحده. |
| `ComfyUI-MVAdapter` | تكييف/توليد متعدد المناظير. | مجلد موجود؛ لا يُعد مسار إنتاج موثقاً في المكتبة. |
| `ComfyUI-GGUF` | دعم نماذج/أوزان GGUF. | مجلد موجود؛ آخر تدقيق حي سجّل عدم ظهور عقد GGUF بسبب اعتماد Python مفقود. لا تثبّت اعتماداً أو أوزاناً كبيرة دون موافقة. |

### 5.4 حزم Unity المعلنة مباشرة

المشروع يعلن `Unity 6000.6.10f1`. الحزم أدناه من `Packages/manifest.json` كما قُرئت في 2026-12-07؛ ملف `packages-lock.json` هو مرجع الحل الفعلي، وليس دليلاً على اختبار runtime.

| المجموعة | الحزم المعلنة |
| :--- | :--- |
| **استيراد/بناء وتطوير** | `com.unity.cloud.gltfast 6.14.1`; `com.unity.pipeline 1.0.1`; `com.unity.ide.rider 3.1.1`; `com.unity.ide.visualstudio 2.0.29`. |
| **Gameplay / Animation / Rendering** | `com.unity.inputsystem 1.20.2`; `com.unity.cinemachine 3.1.8`; `com.unity.animation.rigging 6.6.0`; `com.unity.ai.navigation 2.0.17`; `com.unity.behavior 1.0.17`; `com.unity.render-pipelines.universal 17.6.0`; `com.unity.visualeffectgraph 17.6.0`; `com.unity.probuilder 6.1.4`; `com.unity.terrain-tools 5.3.4`; `com.unity.2d.tilemap.extras 9.0.1`; `com.unity.ugui 2.6.0`; `com.unity.addressables 2.11.2`. |
| **خدمات وذكاء** | `com.unity.ai.inference 2.6.1`; `com.unity.services.vivox 16.13.0`; `com.convai.convai-sdk-for-unity 5.0.0`. |
| **Unity MCP (الحزمة الأساسية والوحدات)** | `com.ivanmurzak.unity.mcp 2.0.1`; الإضافات `animation`, `cinemachine`, `inputsystem`, `navigation`, `particlesystem`, `probuilder`, `splines`, `terrain`, `tilemap`, `timeline`، كل منها `2.1.12`. هذه وحدات حزمة Unity؛ لا تساوي وحدها خادم MCP شغالاً. |
| **وحدات Unity القياسية** | 36 إدخالاً من `com.unity.modules.*`، كلها معلنة `1.0.0`: `accessibility`, `adaptiveperformance`, `ai`, `androidjni`, `animation`, `assetbundle`, `audio`, `cloth`, `director`, `imageconversion`, `imgui`, `jsonserialize`, `particlesystem`, `physics`, `physics2d`, `physicscore2d`, `screencapture`, `terrain`, `terrainphysics`, `tetgen`, `tilemap`, `timelinefoundation`, `ui`, `uielements`, `umbra`, `unityanalytics`, `unitywebrequest`, `unitywebrequestassetbundle`, `unitywebrequestaudio`, `unitywebrequesttexture`, `unitywebrequestwww`, `vectorgraphics`, `vehicles`, `video`, `wind`, `xr`. |

**تعارض يجب حله قبل أعمال Cinemachine:** الـ manifest يطلب `com.unity.cinemachine 3.1.8`، بينما lock الحالي يحل إلى `6.6.0` مع `source=builtin`. لم نعدّل أي ملف Unity؛ افحص سبب مصدر الحزمة وسياسة إصدار Unity قبل تغيير أي من الملفين. كذلك إدراج `Convai SDK` في manifest لا يثبت أن المنتج أو الخدمات السحابية أو مفاتيحها جاهزة للتشغيل.

### 5.5 MCPs والإضافات والمهارات على مستوى المستخدم

هذه تكاملات إعدادات مستخدم محلية وليست تبعيات Git للمشروع. أسماء الخوادم تُسجّل هنا لتوجيه البحث؛ `configured` لا يعني `running`، وقد تختلف ملفات الإعداد والتمكين بين Antigravity وGemini/VS Code.

**خوادم MCP الظاهرة في الإعداد المحلي الأساسي (14 اسماً):**

`ai-game-developer`, `blenderwright`, `codebase-memory`, `codegraph`, `docker`, `docling`, `lsp-intelligence`, `nuggets-memory`, `repomix`, `semgrep`, `stitch`, `tree-sitter-analyzer`, `unity`, `visual-studio`.

- `docker` معطل صراحةً في ملف الإعداد الأساسي؛ في ملف profile ثانٍ لا توجد إشارة تعطيل له، لذلك لا نفترض حالته.
- `ai-game-developer` غير معطل صراحةً في الإعداد الأساسي. الملف الثاني يحتوي 13 اسماً، ولا يحتوي `unity`.
- `AutonomousPipeline/config.json` يعرّف `blenderwright`، كما أن `.gemini/settings.json` يعرّف `unity-mcp`. مسارات المستخدم تبقى خارج Git ولا تُنسخ قيم الأسرار إلى المستندات.
- المنافذ الموثقة سابقاً: Blenderwright MCP `9876`؛ Unity Editor MCP `7800`؛ Unity CLI المحلي `7801` (CLI وليس MCP)؛ Visual Studio MCP `3001`. هذه إعدادات/مراجع قديمة وليست تأكيداً بأن المنافذ تستمع الآن.
- الأدوار بحسب الاسم: Unity/game development (`ai-game-developer`, `unity`)، Blender (`blenderwright`)، فهم الشيفرة (`codebase-memory`, `codegraph`, `lsp-intelligence`, `tree-sitter-analyzer`, `repomix`)، الوثائق (`docling`)، التحليل الأمني (`semgrep`)، الذاكرة (`nuggets-memory`)، التصميم (`stitch`)، الحاويات (`docker`)، وبوابة Visual Studio (`visual-studio`). هذه دلالات اسمية؛ افحص وصف الخادم وأدواته قبل الاستخدام.

**مجلدات إضافات Antigravity الموجودة (15، والحالة الفعلية للتمكين غير مستنتجة من وجودها):**

| الإضافة | المجال / الاستخدام | الحالة |
| :--- | :--- | :--- |
| `canva`, `figma` | تصميم بصري ونماذج واجهات. | المجلدان موجودان؛ لم يُتحقق من تسجيل الدخول أو التفعيل. |
| `chrome-devtools-plugin` | أدوات المتصفح/التطوير للويب. | المجلد موجود؛ التشغيل غير متحقق. |
| `coderabbit` | مراجعة تغييرات الشيفرة. | المجلد موجود؛ لا تعتبره بديلاً عن مراجعة واختبارات المشروع. |
| `context7` | استرجاع مراجع ووثائق مكتبات. | المجلد موجود؛ التوفر الحي غير متحقق. |
| `egm` | إضافة عامة؛ الاسم وحده لا يكفي لتحديد دور دقيق. | افحص ملف تعريف الإضافة قبل الاعتماد عليها. |
| `firebase`, `supabase` | تكاملات خدمات التطبيقات/البيانات الخلفية. | مجلدات موجودة؛ لا توجد إثباتات اتصال مشروع Games-dev بها. |
| `gdrive`, `notion` | تكامل مستندات/مساحات عمل. | مجلدات موجودة؛ ليست تخزيناً لمصدر المشروع. |
| `leapwork-play` | أتمتة/تشغيل خطوات UI بحسب تعريف الإضافة. | المجلد موجود؛ لا يوجد اختبار تشغيل هنا. |
| `modern-web-guidance-plugin` | إرشادات بناء واجهات الويب. | المجلد موجود؛ ليس اعتماداً برمجياً للمشروع. |
| `postman` | تطوير/اختبار واجهات API. | المجلد موجود؛ لا يثبت اختبار endpoints حالياً. |
| `superpowers` | أدوات/مهارات لسير عمل الوكلاء. | المجلد موجود؛ الحالة الفعلية غير متحققة. |
| `unity` | تكامل تطوير Unity. | المجلد موجود؛ مستقل عن حزم Unity MCP في المشروع. |

**مهارات المستخدم العامة (46 مجلداً في `C:\Users\mrfad\.copilot\skills\`; ليست مكتبات تشغيل للمشروع):**

| المهارة | الوظيفة المختصرة |
| :--- | :--- |
| `accidental-data-loss-prevention` | يفرض التوقف وطلب الموافقة قبل أوامر حذف/إتلاف البيانات. |
| `bigquery-ai-ml` | تحليلات ML/GenAI المدمجة في BigQuery، بما فيها التنبؤ والبحث الدلالي. |
| `bigquery-bigframes` | كتابة Python لمعالجة/تعلم آلي عبر BigQuery DataFrames. |
| `bigquery-data-transfer-service` | اكتشاف وفحص إعدادات نقل بيانات BigQuery DTS. |
| `bigquery-graph-author` | تصميم وإنشاء والتحقق من BigQuery property graphs. |
| `bigquery-graph-query` | كتابة استعلامات GQL وGraph على الرسوم الموجودة. |
| `bigquery-observability` | استخراج telemetry عن الوظائف والسعات وموارد BigQuery. |
| `bigquery-optimization` | تحسين استهلاك/سعة التخزين والاستعلامات في BigQuery. |
| `bigquery-troubleshooting` | تشخيص سبب فشل أو بطء وظائف BigQuery. |
| `building-data-apps` | بناء لوحات/تطبيقات React أو Streamlit فوق بيانات GCP. |
| `cloud-databases-onboarding` | اختيار خدمة قاعدة بيانات GCP وبدء إعدادها. |
| `codebase-memory-mcp` | تتبع المعمارية والعلاقات والتدفق في قواعد شيفرة كبيرة. |
| `coding-workflow` | تنظيم تشخيص وتعديل واختبار مستودعات البرمجيات. |
| `curate-context` | إنشاء/استيراد/إصلاح/نشر Knowledge Catalog context sets وOKF؛ له بوابات موافقة خاصة. |
| `data-autocleaning` | تنظيف وتحويل جودة بيانات Dataform/dbt/BigQuery. |
| `dataform-bigquery` | إنشاء وصيانة Dataform SQLX ومصادر BigQuery. |
| `dbt-bigquery` | إنشاء/استكشاف/تحسين نماذج dbt لـ BigQuery. |
| `discover-assets` | اكتشاف أصول GCP وقراءة metadata/schema والسياسات. |
| `enforcing-resource-attribution` | فرض attribution/labels عند أوامر `bq` و`gcloud` ذات الصلة. |
| `federate-lakehouse-catalog` | ربط كتالوج Iceberg بعيد بـ BigLake/BigQuery. |
| `gcp-data-pipelines` | توجيه اختيار مهارة بناء خط بيانات GCP المناسبة. |
| `gcp-dataflow` | تطوير وتشغيل واستكشاف Apache Beam على Dataflow. |
| `gcp-pipeline-orchestration` | إعداد وتشغيل تدفقات Composer/Airflow. |
| `gcp-pipeline-resource-provisioning` | إدارة provisioning لموارد خطوط البيانات عبر deployment YAML. |
| `gcp-spark` | كتابة وتشغيل وتحسين PySpark وSpark على Dataproc. |
| `gcp-spark-observability` | جرد ومراقبة Spark/Dataproc وقياساته وتكاليفه. |
| `gcp-spark-troubleshooting` | تشخيص وظائف Spark/Dataproc الفاشلة أو البطيئة. |
| `gcs-security-assessment` | تقييم إعدادات الأمان والوصول في Cloud Storage. |
| `gh-skill` | اكتشاف/عرض/تثبيت/تحديث/نشر Agent Skills بواسطة gh. |
| `globestudio` | إنشاء وتحرير خرائط/كرات أرضية منقطة ووسائطها. |
| `google-cloud-storage-basics` | رفع/تنزيل/إدارة كائنات وإعدادات Cloud Storage. |
| `google-cloud-storage-bucket-architect` | تصميم وإنشاء buckets آمنة وملائمة للتكلفة. |
| `google-cloud-storage-fuse` | تركيب GCS كمسار POSIX عبر Cloud Storage FUSE. |
| `grill-me` | استجواب تحليلي لتحسين خطة أو تصميم قبل التنفيذ. |
| `impeccable` | تصميم/نقد/تحسين واجهات المستخدم وتجارب الويب/التطبيقات. |
| `managing-python-dependencies` | إدارة تبعيات Python والبيئات. |
| `ml-best-practices` | ممارسات تطوير نماذج ML. |
| `notebook-guidance` | إرشادات تحرير واختبار notebooks. |
| `review-and-refactor` | مراجعة وإعادة هيكلة شيفرة المشروع حسب التعليمات. |
| `robust-code` | أنماط لكتابة شيفرة متينة ومعالجة أخطاء أفضل. |
| `schema-mapping` | تحليل وتوثيق خرائط تحويل المخططات. |
| `skill-repair` | إصلاح تعريفات/ملفات المهارات. |
| `skill1` | وصف عام فقط (`Description 1`)؛ لا يُعتمد قبل فحص ملفه. |
| `three-live-authoring` | مهارة تأليف متخصصة؛ راجع `SKILL.md` لمعرفة نطاقها الدقيق قبل الاستخدام. |
| `unity-sdk-review` | مراجعة Sentry Unity SDK تحديداً؛ لا يُفترض أنه مراجعة عامة لمشروع UnityAssetLab. |
| `web-design-guidelines` | تدقيق واجهات الويب وفق إرشادات الوصول وتجربة الاستخدام. |

أسماء المهارات وأدوارها جرد للمجلدات الظاهرة، لا توثيق لتنشيط كل مهارة أو تضمينها في كل برنامج. ملف المصدر لكل وصف هو `C:\Users\mrfad\.copilot\skills\<name>\SKILL.md`; مهارات GCP لا تدخل خط Games-dev ما لم يستدعها المستخدم صراحةً.

### 5.6 حالة المكتبة وخطوة Unity التالية

- آخر تقرير تدقيق للأصول (2026-12-06) أورد `3,131` أصلاً و`975` مهمة في طابور إعادة المعالجة، وأن بيانات الترخيص كانت غير معروفة لكل الصفوف التي فُحصت. هذه **لقطة تاريخية**؛ لا تُستخدم كقياس حالي دون قراءة قاعدة البيانات بوضع `?mode=ro`.
- لا تُسوّق أي حزمة أو أصل تجاري قبل حسم مصدر الترخيص، ولا تعتبر أداة التحسين ناجحة نوعياً حتى يراجع المخرج بصرياً وهندسياً داخل سياق اللعبة.
- **محتوى UnityAssetLab عند جرد 2026-12-07:** تحت `Assets/` توجد 4 ملفات C#: `MixamoHumanoidImporter.cs`, `StudioAutoPrefabImporter.cs`, وملفا `TutorialInfo`؛ لا يظهر كود Gameplay في هذه الملفات الأربعة. هذا جرد امتداد/مسار فقط، لا تقييم اكتمال المشروع.
- `MixamoHumanoidImporter.cs` يضبط FBX تحت `Assets/MixamoAnimations` و`Assets/TestCharacters` كـ Humanoid ويعرض أمر إعادة استيراد؛ لا يطبّق retargeting أو منطق gameplay.
- `StudioAutoPrefabImporter.cs` ينشئ Prefab من الملفات المستوردة تحت `Assets/StudioImport` (`.glb/.gltf/.fbx/.obj`) في `Assets/StudioPrefabs`; يجب التحقق من مخرجات importer والمواد في Unity قبل اعتبار الاستيراد ناجحاً.
- **خط أساس UnityAssetLab عند جرد 2026-12-07:** المستودع المتداخل على `main`، remote `origin` يشير إلى `egtya7-ux/UnityAssetLab`, و`git rev-parse --verify HEAD` فشل (`128`؛ لا يوجد commit HEAD صالح). توجد `1,199` staged و`12` unstaged و`24` untracked تغييرات. هذا لا يُعد خط أساس آمناً للكتابة أو commit؛ الانتقال التالي قراءة فقط حتى يفهم المستخدم/المطور هذه الحالة. لا تفتح Unity ولا تعدّل manifest/lock ولا تعِد ترتيب التغييرات ضمن تنظيف المستندات.
