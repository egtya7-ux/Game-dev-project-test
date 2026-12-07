# Games-dev Unified Studio (`G:\Games-dev`)

منظومة محلية متكاملة لإدارة، فحص، ترميم، إكساء، توليد، وتصدير أصول تطوير الألعاب (`3,131` أصل في `knowledge.db`) عبر **لوحة تحكم عربية موحّدة** تربط:
- **ComfyUI 0.47 (`--lowvram`)**: توليد صور محلي (`SDXL Turbo`) + إكساء 360° PBR (`Hunyuan3D-2.1`) + **274 قالباً مجانياً** بمعاينات تفاعلية (قبل/بعد).
- **LocalAI v5.2.0 (`8080`) + Hybrid AI Gateway (`8788`)**: تشغيل النماذج اللغوية محلياً على الرام (`qwen2.5-1.5b-instruct` عبر `windows-llama-cpp`) مع بوابة هجينة تربط `LocalAI` و`Ollama` و`OpenRouter` و`NVIDIA NIM`.
- **Blender 5.3 + F3D + gltf-transform**: تنظيف وتنعيم المجسمات وتوليد `Smart UV` و`LOD/UCX`، دمج خامات `Unity URP MaskMap`، تركيب هيكل `Rigify`، وتصوير معاينات `768×768` تلقائياً مع نظام **مقارنة (قبل / بعد) واعتماد صريح** (مع نسخ احتياطي في `_studio_backup/`).
- **البوابات التفاعلية (MCP)**: `Blenderwright MCP (9876)` · `Unity 6 MCP (7800/7801)` · `Visual Studio 2026 MCP (3001)` + مهارات `using-unity`.

> **الدليل البصري التفاعلي للمعمارية:** افتح [docs/PROJECT_ARCHITECTURE_EXPLAINER.html](docs/PROJECT_ARCHITECTURE_EXPLAINER.html) في أي متصفح لعرض المعمارية الطبقية ودورة الترميم وجدول المنافذ بصرياً (بمظهر فاتح/داكن).

---

## 1. التشغيل السريع والخدمات الحية (Quick Start)

- **التشغيل الموحّد بنقرة واحدة:** شغّل [START_STUDIO_ALL.bat](START_STUDIO_ALL.bat) (يمر عبر بوابة الامتثال `compliance_gate.py` ثم يشغّل الخدمات الأساسية صامتاً، ويدعم `--with-comfyui` و`--stop-owned`).
- بعد التشغيل، تُدار جميع الخدمات والبرامج (**ComfyUI، LocalAI، Ollama، المعرض، بوابة الذكاء، البحث الدلالي، Blender، Unity**) مباشرة من لوحة التحكم الواحدة `http://127.0.0.1:8787/`.

| الخدمة | الرابط المحلي | الوظيفة |
| :--- | :--- | :--- |
| **لوحة التحكم الموحّدة (4 صفحات)** | `http://127.0.0.1:8787/` | 1) الترميم وإصلاح المكتبة + الفحص الهندسي العميق للـ GLB ومقارنة قبل/بعد · 2) التوليد والذكاء · 3) قوالب ComfyUI التفاعلية (274 قالب) · 4) كل الخدمات وMCP. |
| **معرض الأصول الذكي (Gallery)** | `http://127.0.0.1:8765/GALLERY.html` | تصفح `3,131` أصل، بحث فوري `FTS5` + بحث دلالي `txtai`، معاينة 3D 360°، فاحص صور غير متزامن، وشريط تنقل موحّد. |
| **بوابة الذكاء الهجينة (Gateway)** | `http://127.0.0.1:8788/health` | توجيه الطلبات بين `LocalAI (8080)` و`Ollama (11434)` و`OpenRouter` و`NVIDIA NIM`. |
| **البحث الدلالي (txtai CPU)** | `http://127.0.0.1:8789/health` | بحث دلالي بالمعنى بالعربية والإنجليزية على المعالج دون استهلاك VRAM. |
| **LocalAI v5.2.0 (RAM)** | `http://127.0.0.1:8080/` | استدلال محلي على 32GB DDR5 RAM (`qwen2.5-1.5b-instruct` + `windows-llama-cpp`). |
| **ComfyUI 0.47 (`--lowvram`)** | `http://127.0.0.1:8188/` | توليد الصور (`SDXL Turbo`) وإكساء 360° PBR (`Hunyuan3D-2.1`) على `RTX 5060 8GB`. |

---

## 2. هيكل المستودع (Repository Layout)

```text
Games-dev/
├── START_STUDIO_ALL.bat                # نقطة التشغيل والإيقاف الآمن الموحّدة
├── AGENTS.md                           # الدستور الإلزامي وقواعد التحقق وحدود العتاد
├── README.md                           # هذا الملف — الدليل الرئيسي
├── SYSTEM_TOOLS_INDEX.md               # الفهرس الهندسي لكل سكربت وأداة ونقطة API
├── CHANGELOG.md                        # السجل الزمني للتحديثات والمراحل
├── .agents/rules/                      # قواعد الوكلاء الإلزامية
├── AutonomousPipeline/
│   ├── control_center.py               # خادم لوحة التحكم الموحّدة (8787)
│   ├── studio_dashboard_ui.py          # واجهة اللوحة العربية ذات الصفحات الأربع + نافذة قبل/بعد
│   ├── hybrid_gateway.py               # بوابة الذكاء الهجينة (8788)
│   ├── start_all_services.py           # مشغّل ومدير الخدمات المنفصل (DETACHED_PROCESS)
│   ├── configs/                        # ملفات إعداد مرجعية (ComfyUI Paint Workflow + LocalAI YAML)
│   ├── tools/                          # المحركات: studio_job_runner, studio_repair_engine, gpu_guard, game_asset_prep_worker...
│   └── tests/                          # اختبارات الوحدة والتكامل (Phase 1–10)
├── Assets/_Pipeline/                   # سكربتات بناء المعرض والفهرسة والبحث الموحّد (43 ملف Python نشط)
└── docs/
    ├── PROJECT_ARCHITECTURE_EXPLAINER.html  # الدليل البصري التفاعلي للمعمارية (visual-explainer)
    ├── ARCHITECTURE_AND_GOVERNANCE.md       # المعمارية والحوكمة وحدود RTX 5060
    ├── ROADMAP_AND_TEMPLATES.md             # خارطة الطريق وقوالب التوسع
    ├── architecture/                        # تقارير التوحيد والقرارات الهندسية
    └── memory/MAIN_AGENT_LOG.md             # الذاكرة التشغيلية الموثّقة
```

> **ملاحظة حول الملفات المستبعدة من Git (`.gitignore`):** حزم الأصول الثنائية الضخمة (`Assets/01..06`), قواعد البيانات (`knowledge.db`), البيئات الافتراضية (`.venv`), أوزان النماذج (`.safetensors`, `.gguf`), البرامج الخارجية (`Tools/`), وأي ملفات `.env` مستبعدة تماماً لحماية الخصوصية والحفاظ على حجم المستودع خفيفاً (`~1.7 MB`).

---

## 3. المتطلبات لتشغيل النظام على جهاز جديد
1. **Python 3.11** (إنشاء بيئة `AutonomousPipeline\.venv` وتثبيت `AutonomousPipeline/requirements.txt` + `pillow`).
2. **البرامج الخارجية الاختيارية حسب الحاجة:** `Blender 5.3`، `F3D`، `Node.js + @gltf-transform/cli`، `ComfyUI` (مع نسخ [Hunyuan3D_Paint_Studio.json](AutonomousPipeline/configs/Hunyuan3D_Paint_Studio.json))، `LocalAI v5.2.0` (مع نسخ [qwen2.5-1.5b-instruct.yaml](AutonomousPipeline/configs/qwen2.5-1.5b-instruct.yaml))، و`Unity 6`.
3. **ملاحظة المسار:** المسار الافتراضي للسكربتات هو `G:\Games-dev` (في حال التثبيت على قرص آخر يلزم ضبط المسار في إعدادات البيئة).

---

## 4. الفهرس الرسمي للتوثيق (قاعدة الملفات الـ 7 المعتمدة)

1. **[AGENTS.md](AGENTS.md)** — الدستور الإلزامي، قاعدة التحقق، وحدود الأمان والعتاد.
2. **[README.md](README.md)** *(هذا الملف)* — الدليل الرئيسي والتشغيل السريع.
3. **[SYSTEM_TOOLS_INDEX.md](SYSTEM_TOOLS_INDEX.md)** — الفهرس الهندسي للأدوات والسكربتات.
4. **[docs/ARCHITECTURE_AND_GOVERNANCE.md](docs/ARCHITECTURE_AND_GOVERNANCE.md)** — المعمارية والحوكمة وسياسة الذكاء الهجين.
5. **[docs/ROADMAP_AND_TEMPLATES.md](docs/ROADMAP_AND_TEMPLATES.md)** — خارطة الطريق وقوالب الوكلاء.
6. **[CHANGELOG.md](CHANGELOG.md)** — السجل الزمني الموحّد للتحديثات.
7. **[docs/memory/MAIN_AGENT_LOG.md](docs/memory/MAIN_AGENT_LOG.md)** — السجل التشغيلي الموثّق.

---

## 5. أوامر التحقق (Verification Gates)

```powershell
& "G:\Games-dev\AutonomousPipeline\.venv\Scripts\python.exe" "G:\Games-dev\AutonomousPipeline\tools\compliance_gate.py"
& "G:\Games-dev\AutonomousPipeline\.venv\Scripts\python.exe" -m unittest discover -s "G:\Games-dev\AutonomousPipeline\tests" -v
& "G:\Games-dev\AutonomousPipeline\.venv\Scripts\python.exe" "G:\Games-dev\AutonomousPipeline\supervisor.py" --once --no-llm
```
