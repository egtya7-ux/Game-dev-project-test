# Roadmap, Templates & Sandbox Registry (`ROADMAP_AND_TEMPLATES.md`)

المرجع الموحد لأولويات التطوير النشطة، قوالب بناء الوحدات والوكلاء الجدد، وبنك الأفكار والعزل في `G:\Games-dev`.

---

## 1. الثوابت المعمارية المحمية (Immutable Core Invariants)
1. بيئة `AutonomousPipeline\.venv` تبقى Python `3.11` مع `google-antigravity>=0.1.24` و`protobuf>=7.35`.
2. بيئة `Tools\ComfyUI\.venv` تبقى Python `3.11` مع `torch==2.7.1+cu128` لتوافق عجلات C++ (`custom_rasterizer`, `mesh_inpaint_processor`).
3. `Assets\_Pipeline\qa_contracts.py` يبقى وحدة عقود أحادية الاتجاه لتعبيرات QA (صفر استيراد دائري).
4. `AutonomousPipeline\workflows\studio_cycle.py` يبقى مفصولاً عن `autonomous_studio_daemon.py` المعزول.
5. يجب أن تنجح اختبارات `AutonomousPipeline\tests\` عند تشغيلها فعلياً (`exit code 0`); لا يُعد رقم نجاح تاريخي مثل `20/20` إثباتاً للحالة الحالية.

---

## 2. أولويات التطوير وبوابات الإنجاز (Roadmap & Gates)

> الحالات أدناه تصف ما نُفذ في الكود وفق السجل؛ لا تعني أن الخدمات شغالة الآن أو أن المخرجات اجتازت قبولاً نوعياً حديثاً.

| البوابة / المرحلة | الحالة | النطاق |
| :--- | :---: | :--- |
| **Gate 1 — الأساس والتدفق الآمن** | مكتمل | `knowledge.db` (WAL)، `studio_core.py`، `undo_ledger.py`، `perceptual_dedup.py`، `watchdog_inbox.py`. |
| **Gate 2 — المصنع ثلاثي الأبعاد والمعرض** | مكتمل | `blender_factory_worker.py` (حفظ الخامات + عظام 17-bone + GLB)، `GALLERY.html` v5 (`<model-viewer>` WebP + `Online3DViewer`)، `control_center.py` (`8787`). |
| **Gate 3 — الذكاء الهجين والبحث الدلالي** | مكتمل | `hybrid_gateway.py` (`8788`)، `SigLIP 2` (`1,819` 3D)، `CLAP` (`453` صوت)، `txtai + FAISS` (`3,131` أصل). |
| **Gate 4 — الإكساء والتصدير إلى Unity** | منفذ برمجياً؛ التحقق الحي حسب الحاجة | `/api/hunyuan-paint`، `/api/remesh-uv`، و`StudioAutoPrefabImporter.cs`. `manifest.json` يعلن `glTFast 6.14.1`; راجع `packages-lock.json` قبل أي إصدار أو ادعاء تشغيل. |
| **Gate 5 - Unity import and quality acceptance** | Initial code integration; acceptance incomplete | The prep worker preserves static LOD0 with reduced LODs disabled, restores UCX by source mesh name, and exports rigged meshes with armatures. Unity 6000.6.10f1 batchmode on `Sandbox/LODGroup_UnityAssetLab_Validation` imported all 7 GLBs (10 renderers) plus metadata, then the current importer produced 1 overwritten prefab with 1 renderer, 0 `LODGroup`, and 0 `MeshCollider`. Gallery `/api/export-unity` still copies a single `*_game_ready.glb`; it does not receive mesh-prep output bundles. UnityAssetLab remains untouched because its nested Git baseline is invalid and heavily dirty. |

**Isolated LODGroup and UCX prototype status (2026-12-08):** The sandbox builder reads the sidecar, groups six GLBs into three LOD levels under one `LODGroup`, maps next-level thresholds (`0.5`, `0.25`, then `0`), and copies UCX source transform chains. Pre-fix GLB geometry inspection showed exact UCX/LOD0 bounds and LOD triangle counts decreasing (`Chassis: 320/160/80`, `Wheel_FL: 92/46/23`), but `UCX_Chassis` contained `639` triangles, above Unity 6000.6's `255`-triangle convex MeshCollider limit; `UCX_Wheel_FL` contained `182`. Root cause: `bmesh.ops.convex_hull` was run on the complete source BMesh, leaving input faces beside the hull. The worker has now been hardened to build from a vertex-only point cloud, remove `geom_interior`/`geom_unused` vertices, reject degenerate `<4`-face or `0`-triangle hulls, preserve axis extrema, report `bounds_max_delta`, combine all LOD0 meshes into `{stem}_prep.glb` even when `generate_colliders=False` (failing on `missing_lod0_files`), and decimate to a `220`-triangle target; pure-CPU `validate_prep_bundle()` covers all 14 edge cases + **`17/17` CPU regression tests pass** (`test_06` Blender fixture skipped in the CPU-only pass). Sandbox `fixture_car_prep.glb` remains the pre-fix `639`-triangle file (not replaced without approval). Unity batchmode previously exited `198` due to missing active Editor/headless entitlement. Do not promote or claim Gate 5 acceptance until one approved `test_06` Blender run verifies the updated worker, the Sandbox fixture is refreshed with backup+approval, a licensed Unity run executes `LODFixtureVerifier.VerifyLODGroupPrototype`, and visual LOD switching is verified.

### مسودة عمل وتجارب تدريجية (قابلة للتحديث)

هذه مسودة تشغيلية داخل خارطة الطريق المعتمدة، وليست خطة نهائية أو إثبات قبول. نبدأ من أساس موثوق، ونرقّي كل بند فقط بعد اختبار موثق؛ لا نخلط بين اكتمال الكود وقبول جودة الأصل.

| الترتيب | المجال | العمل / التجربة | بوابة الخروج |
| :--- | :--- | :--- | :--- |
| **أولي 0** | خط الأساس والسلامة | حفظ خريطة التغييرات الحالية في `Games-dev` و`UnityAssetLab`؛ عدم الكتابة فوق أصول المصدر أو الملفات المقفلة؛ تسجيل الإصدارات والحالة قبل أي تجربة. | مسارات العمل معروفة، ملفات المصدر محفوظة، ولا يُخلط الفرع أو الـHEAD بين المستودعين. |
| **أولي 1** | عقد الأداة | حسم نواتج `game_asset_prep_worker` لكل نمط: مع/دون LOD، مع/دون UCX، FBX/OBJ/GLB، rigged/static، وما الذي يستهلكه كل مستدعٍ. | اختبارات صغيرة تثبت أن كل مسار يعيد الملف المطلوب أو فشلاً صريحاً؛ لا نجاح زائف ولا فقد لـ`exports["glb"]`. |
| **أساسي 1** | LOD وهندسة المركبة | اختبار الملفات المنفصلة على fixture متعدد الأجزاء؛ التحقق من counts ونسب المضلعات والخامات والمحاور والمحاذاة، والتأكد من سلامة UCX وملف `prep`. | المخرجات قابلة للفتح، لا تتراكب نسخ LOD في ملف الفرد، وUCX موجود فعلياً في المخرج الذي يعلن وجوده. |
| **أساسي 2** | الحماية والمنسّق | توحيد جميع مستدعي Blender ذات الصلة خلف نفس بوابة الموارد وGPU/Unity، ومراجعة `sequential_only` و`requires_unity_stopped` وسياسة الترخيص. | اختبارات محاكاة تثبت الحجب عند lock/Unity/RAM غير الملائمة، وتسجيل telemetry لنجاح وفشل المهمة وفق نتيجتها الفعلية. |
| **أساسي 3** | جودة ما قبل/بعد | إضافة تحقق هندسي وصورة preview لكل مخرج؛ إبقاء التغيير في staging وموافقة المستخدم قبل اعتماد الأصل. | الأصل لا يتغير قبل الموافقة، والاختبار يلتقط قصّ المجسم أو التشوه أو ضياع الخامات/الأجزاء. |
| **إضافي 1** | Unity Import | تحديد مستهلك `lod_metadata` أو إنشاء Importer فعلي يضبط Renderer references و`LODGroup` وعتبات الانتقال؛ اختبار prefab في مشروع معزول بعد فهم حالة المستودع. | Unity ينشئ prefab صحيحاً ويمكن التحقق من تبديل LOD عند مسافات/أحجام شاشة مختلفة. |
| **تكميلي 1** | ضغط Meshopt | اختبار الضغط منفصلاً عن توليد LOD على عينات GLB، مع مقارنة فتح الملف والخامات والأحجام قبل/بعد. | لا يُقبل توفير الحجم إذا انكسر الاستيراد أو تغيرت الخامات/الشكل؛ تسجل النسبة مع العينة والإصدار. |
| **ثانوي 1** | تجربة مركبة حقيقية | تشغيل واحد على نسخة اختبارية من vehicle pack بعد اجتياز الاختبارات السابقة؛ فحص silhouette والعجلات والمحاور ومواد الهيكل وUCX بصرياً وهندسياً. | مراجعة بشرية قبل/بعد وقائمة تحقق مكتملة؛ لا استبدال للأصل تلقائياً. |
| **مستقبلي** | تحسينات المكتبة | تعميم المسار على أنواع أصول أخرى، ضبط نسب LOD حسب الفئة، قياس زمن/حجم/جودة، ثم إدخال نتائج مقبولة في معايير المكتبة. | تكرار النجاح على عينات متنوعة مع سجل نتائج قابل لإعادة الإنتاج؛ لا تعميم من عينة مركبة واحدة. |

**Verified remaining contracts before the next test:** define a safe handoff that carries per-LOD GLBs, `lod_metadata.json`, and UCX geometry together; change the Unity importer to group matching variants under one `LODGroup`, retain all renderers, and convert UCX geometry into collision components; verify screen thresholds, scale/material preservation, and visual switching in the isolated fixture before production acceptance.

### مسار البحث الثاني — Ollama وLocalAI

| المرحلة | القرار الحالي | العمل المطلوب |
| :--- | :--- | :--- |
| **قرار المزودين** | الاحتفاظ بكليهما بأدوار وظيفية: Ollama لخدمة LLM المباشرة؛ LocalAI لمسارات MCP/agents أو backend متخصص يثبت فائدته. لا يُحسم القرار بوجود الوزن أو سهولة تنزيله. | قارن جودة عربي/كود/رؤية، نجاح tool schema، استقرار الخدمة، قابلية التكامل، الترخيص، زمن/ذاكرة التنفيذ. سجل نتيجة منفصلة لكل task/provider/model. |
| **البوابة** | `hybrid_gateway.py` نقطة توحيد لمزودي LocalAI وOllama وغيرهما؛ ترتيب fallback لا يكفي لتحديد ملاءمة المهمة. | provider/model صريحان، health check، timeout، سجل لكل fallback، وتعطيل fallback الصامت الذي يبدل النموذج/المخرجات. |
| **محفظة النماذج العامة** | مرشحو البداية (غير مشروطين بالمخزون): Qwen3 8B/4B للمشرف، Qwen2.5-Coder 7B/3B للكود، Qwen2.5-VL 3B للرؤية/OCR المساعد، BGE-M3 للبحث متعدد اللغات؛ ASR/TTS العربية تحتاج اختباراً مستقلاً. التفاصيل في `SYSTEM_TOOLS_INDEX.md`. | اختبار suite عربي/إنجليزي مصغر لكل دور؛ تحقق من الحجم الكمي، backend، السياق، license، JSON/tools، latency، ومقياس نوعي بشري. لا تثبيت لموديل على أساس بطاقة تسويقية أو تنزيله مسبقاً. |
| **استيراد الملفات** | Ollama يوثق استيراد GGUF/Safetensors من مسار خارجي عبر Modelfile؛ LocalAI يوثق ملفات ومصادر محلية وسجل Ollama. وجود ملف خارج مخزن أحدهما ليس مانعاً ولا سبب اختيار. | لا حاجة لمقارنة نسخ الأوزان إلا إذا كانت مشاركة القرص هدفاً. عند اختبارها تحقق من القالب والسياق والـbackend واستهلاك القرص فعلياً؛ لا تنقل أو تعيد تسمية الملفات الأصلية. |
| **التحكم بالموارد** | Ollama وLocalAI قادران على CPU/GPU placement/offload وفق backend؛ RAM لا تحل حد الأداء أو الذاكرة الكلي. | سجل VRAM/RAM قبل وبعد، CPU/GPU split، TTFT/tokens-per-sec، طول السياق، unload والاستقرار. حافظ على GPU lock واحد وanti-affinity مع ComfyUI/Blender. |
| **المهام متعددة الوسائط** | LocalAI يقدم كتالوج backends أوسع (ASR/TTS، image/video، embeddings/rerankers وغيرها)؛ ComfyUI يبقى المسار الحالي لتوليد/إكساء الصور و3D. | اختر backend واحداً لحالة حقيقية، تحقق من دعم Windows/CUDA في النسخة المثبتة، ثم قارن جودة وخامات/صوت وموارد مع المسار الحالي. لا تعمم capability table على كل backend. |
| **Agents وذاكرة/MCP** | LocalAI مفيد إذا أُريد تنفيذ MCP server-side وsaved agents/skills؛ Ollama يقدّم tool-call من النموذج ويترك إدارة الحلقة للتطبيق. | MCP allowlist، أقل صلاحية، إيقاف/موافقة قبل الكتابة، حد iterations، سجل audit. الذاكرة الدائمة والشخصية تظل مسؤولية التطبيق ولا تُفترض من provider. |

لا تُعلن نجاح مسار أو backend إلا بقياس: task quality، CPU/GPU split، VRAM/RAM، TTFT/tokens-per-sec، استقرار السياق، توافق الأداة، والتعافي عند الفشل. لا تُدمج نتائج benchmark من مزود آخر أو حجم القرص كدليل جودة. جدول توافق LocalAI هو نقطة اكتشاف للـbackends، لا اعتماد تشغيل.

### خطة التنفيذ — مخزن النماذج المحلي وربط الأدوار والسحابة

#### المسار A: استعادة الأوزان المحلية وتجهيزها

| المرحلة | التنفيذ | بوابة القبول |
| :--- | :--- | :--- |
| A0 — جرد غير هدّام | لكل اسم من `ollama list` نفّذ `ollama show --modelfile <name>`؛ سجّل مصدر `FROM`، حجم الملف، الصيغة/رأس GGUF، SHA-256، quantization، template/parameters، وإمكانية الوصول إلى الملف. لا تغيّر أو تحذف أي blob أو نموذج. | جدول جرد يميز المصدر الأصلي عن blobs ومشتقات Ollama، ويحدد ما هو GGUF مستعاد فعلاً وما يحتاج إعادة تنزيل. |
| A1 — مجلد canonical | اعتمد مجلداً مخصصاً على C (اقتراح: `C:\AI\Models`) ومجلدات حسب الصيغة/المهمة. افحص المساحة ونظام الملفات والصلاحيات أولاً. استخدم hard link على نفس NTFS volume فقط لتجنب نسخة 20GB إضافية عندما تتطابق hashes؛ وإلا انسخ مرة واحدة وتحقق من SHA-256 قبل/بعد. | لكل ملف مصدر وحيد موثق، hash مطابق، وملف أصلي لم يُعدّل. |
| A2 — استعادة وتجهيز المزود | لاستخراج GGUF مستورد: خذ مسار `FROM` من Modelfile؛ إذا كان blob صالحاً ورأسه GGUF، أعد تسميته/نسخه إلى اسم واضح في canonical directory مع حفظ digest في الجرد. كوّن Ollama Modelfile يشير إلى canonical file؛ أنشئ LocalAI YAML منفصلاً فقط للنموذج الذي نحتاجه هناك، مع backend/template/context واضحين. | كلا المزودين يقرآن نفس الأوزان بلا تغيير للأصل، وتنجح health/inference/structured output. لا تخلط ملفات manifests وblobs الخاصة بـOllama مع ملفات تعريف LocalAI. |
| A3 — بطاقة الدور | لكل وكيل سجّل `provider`, `model`, المهمة، persona/system prompt، skills المسموحة، MCP/tool allowlist، الذاكرة (مصدرها وصلاحياتها)، context/output limits، fallback، licensing/provenance، GPU/CPU placement. الشخصية ليست ذاكرة، وskills ليست صلاحيات تنفيذ. | كل دور معروف ومحدود الصلاحية؛ لا وكيل يقرر وحده حذف/اعتماد أصل أو تجاوز موافقة بشرية. |
| A4 — تحقق نوعي/موارد | شغّل corpus ثابت عربي/إنجليزي للمهام، وقيّم جودة الإجابة/الكود/الرؤية/tool schema، TTFT/tokens-sec، RAM/VRAM، السياق، unload والاستقرار على Ollama وLocalAI عند الحاجة. لا تشغّل منافس GPU ثقيل بالتوازي. | حدود قبول مكتوبة لكل دور، ومراجعة بشرية للمخرجات البصرية/الأصول. |
| A5 — تنظيف اختياري | لا تحذف أي نموذج حتى توجد نسخة canonical موثقة، hash مطابق، نجاح استيراد واختبار على المزود المستهدف، واستقرار الوكلاء. اعرض قائمة صريحة بالأسماء والحجم ثم اطلب موافقة المستخدم قبل أي `ollama rm` أو حذف ملف. | لا حذف جماعي ولا wildcard؛ تحرير مساحة مثبت بعد الحذف المستهدف وبموافقة صريحة. |

**نتيجة تحقق أولية (2026-12-08):** `Hermes-35B:latest` يعرض Modelfile مصدر GGUF في مخزن Hermes؛ الملف المصدر وblob المشار إليه كلاهما 20,214,610,048 بايت، ورأسه `GGUF`، وتطابق SHA-256 بينهما. هذا يثبت إمكانية استعادة هذا الوزن بلا إعادة تنزيل. لم يتم نسخه أو نقله أو حذفه، ولم تُفحص بعد بقية النماذج واحداً واحداً. **لا تحذف هذا النموذج لتوفير المساحة قبل اختيار canonical path والتحقق من تكامل مزودي الخدمة.**

#### المسار B: إعداد السحابة والتناوب الآمن

| المرحلة | التنفيذ | بوابة القبول |
| :--- | :--- | :--- |
| B0 — تثبيت مصدر الحقيقة | القائمة الحالية في `Assets/_Pipeline/hermes_cloud_catalog.json` لقطة مولّدة `2026-11-30`: 9 providers و531 model IDs بحسب counts داخل الملف؛ ليست مستند `docs` ولا قائمة حيّة. حدّث المصدر عبر endpoints الرسمية لكل provider، واحفظ وقت التحديث، الاسم الرسمي، modalities، tool/JSON support، context، السعر/الحدود، سياسة الاحتفاظ والمنطقة، وشروط الترخيص. لا تطبع API keys أو قيم `.env`. | صلاحية كل موديل حيّة مؤكدة من API موثّق أو اختبار account-approved؛ stale/unknown entries تُعطل ولا تُوجّه افتراضياً. |
| B1 — تقسيم الاستخدام | صنّف الطلبات: نص/تخطيط، كود، رؤية، ترجمة/ASR/TTS. لكل task primary وsecondary واحد فقط من providers المؤهلين (مثل OpenRouter كـaggregator، Gemini/NVIDIA/Workers AI/Mistral كمسارات متخصصة بحسب دعم المهمة). الحسّاس/غير المصرح به يبقى محلياً؛ لا ترسل الأصول أو السجلات كاملة للسحابة. | كل اختيار مبرر بقياس جودة، قدرة، data policy، سعر وحدود فعلية للحساب. |
| B2 — سياسة الطلب والفشل | لا تناوب round-robin أعمى. استخدم ترتيباً ثابتاً per-task مع circuit breaker per provider/model، حد إنفاق/token، timeout، سجل latency/cost. احترم `Retry-After` لـ429 مع backoff+jitter؛ 401/403/402 توقف المحاولة السحابية لهذا الحساب/المسار وتطلق إشعاراً؛ لا تبدّل الحسابات أو المفاتيح للتحايل. لا تعمل race أو retries لطلب مدفوع غير idempotent بعد timeout غير محسوم. | اختبارات محاكاة لـ429/5xx/timeouts/auth/budget exhaustion تثبت عدم تكرار الإنفاق وعدم تسريب الطلبات أو تجاهل حدود المزود. |
| B3 — مشاركة العمل بين النماذج | تقسيم pipeline حسب الاختصاص (planner → specialist → reviewer) مع نقل مختصر ومهيكل ومصدّر provenance. لا نرسل الطلب نفسه لكل المزودين؛ لا نرسل سياقاً/صورة/ملفاً إلى مزود جديد إلا بعد سياسة task/data تسمح. fallback عند العطل يبدل إلى نموذج قادر ومكافئ فقط، ويُسجل للمستخدم. | قياس task completion وجودة نهائية وزمن وتكلفة مقارنةً بمزود واحد؛ لا تدهور في JSON/tools أو الخصوصية. |
| B4 — تجربة محدودة ثم تفعيل | اختبر بيانات اصطناعية/منقحة أولاً على مجموعة صغيرة؛ سجّل prompts الاختبارية غير الحساسة ومخرجات/تكاليف مختزلة. بعدها فعّل تدريجياً بموافقة ميزانية واضحة، dashboards/alerts، kill switch وrollback إلى local. | نجاح suite والتكلفة والحدود لكل provider؛ عطل السحابة أو نفاد الرصيد يعيد المسار المحلي/رسالة صريحة دون fallback صامت. |

التناوب بين مزودين مسموح لتوزيع العمل بين خدمات وحسابات معتمدة وضمن حصصها، وليس لتجاوز rate limits أو شروط الاستخدام. توثيق [OpenRouter provider routing/limits](https://openrouter.ai/docs/guides/routing/provider-selection) و[Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits) و[Cloudflare Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/) يبين أن الحدود والتكلفة تختلف حسب الحساب/النموذج، لذلك لا تكفي مهلة ثابتة 15 ثانية.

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

### بوابات قبل أي تعديل في UnityAssetLab

1. سجل الفرع وHEAD وعداد التغييرات staged / unstaged / untracked في المستودع المتداخل، ولا تُسقط أو تعِد ترتيب تغييرات سابقة.
2. افحص `manifest.json`, `packages-lock.json`, و`ProjectVersion.txt` قراءة فقط؛ لا تصلح اختلاف الحزم تلقائياً.
3. لا تفتح Unity Editor أو تبدأ استيراداً قبل موافقة المستخدم وخطة حفظ واضحة عندما يكون خط الأساس غير نظيف.
4. ميّز بين نجاح الترجمة، نجاح الاستيراد، صحة بنية Prefab، ارتباط المواد، والقبول النوعي داخل المشهد.

### العناصر المعزولة (`Assets/_Pipeline/_quarantine_noncompliant/`)
- `autonomous_studio_daemon.py` — استُبدل بـ `AutonomousPipeline/supervisor.py` و`workflows/studio_cycle.py`.
- `hermes_lookdev_swarm.py` — استُبدل بـ `AutonomousPipeline/run_3d_team.py` و`tools/blender_factory_worker.py`.
- `studio_5h_worker.py` — استُبدل بـ `AutonomousPipeline/tools/batch_studio_factory.py`.

---

## Asset Intake Integration Contract (Dry-Run Only) — 2026-12-11

### Scope
- Asset Intake output may be consumed by FileOrganizer / Gallery **only in dry-run mode**.
- No writes to `knowledge.db`, `preview_rel`, source assets, or canonical metadata.
- All DB access must remain `mode=ro`.

### Contract
1. **Input**: intake manifest JSONL (from `AutonomousPipeline/asset_intake/manifest.py`), read-only.
2. **Processing**: FileOrganizer may read manifest entries; must not mutate source files.
3. **Output**: a separate *proposal* JSONL (`asset_intake_proposals.jsonl`) with suggested categories/tags; never applied.
4. **Approval gate**: any application to canonical DB requires a separately reviewed PR + `--commit` flag + human sign-off.
5. **Rollback**: proposals are append-only; canonical state untouched until approval.

### Non-goals (explicitly out of scope)
- No automatic `preview_rel` updates.
- No DB upserts from intake.
- No archive extraction.
