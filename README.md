# Games-dev Studio (`G:\Games-dev`)

منظومة متكاملة لإدارة، تصنيف، إكساء، تجهيز، وتصدير أصول تطوير الألعاب (`3,131` أصل في `knowledge.db`) باستخدام `Blender 5.3`، `ComfyUI (Hunyuan3D-2.1 Paint)`، `SigLIP 2 / CLAP / txtai`، `google-antigravity SDK 0.1.24`، و`Unity 6 (glTFast + Unity-MCP)`.

---

## 1. التشغيل السريع والبوابات الحية (Quick Start)

- **التشغيل الموحد بنقرة واحدة:** شغّل [START_STUDIO_ALL.bat](file:///G:/Games-dev/START_STUDIO_ALL.bat) (يمر عبر بوابة الامتثال `compliance_gate.py` ثم يشغّل جميع الخدمات صامتاً).
- **تشغيل ComfyUI (اختياري للإكساء 360°):** [START_COMFYUI_LOWVRAM.bat](file:///G:/Games-dev/Tools/ComfyUI/START_COMFYUI_LOWVRAM.bat).

| الخدمة | الرابط المحلي | الوظيفة |
| :--- | :--- | :--- |
| **المعرض الرئيسي (Obsidian Glass v5)** | `http://127.0.0.1:8765/GALLERY.html` | التصفح، البحث (`FTS5 + txtai`)، معاينة 3D 360° (`<model-viewer>` / `Online3DViewer`)، `SigLIP 2`، `Hunyuan3D-Paint`، `xatlas`، والتصدير إلى Unity. |
| **لوحة التحكم الموحدة** | `http://127.0.0.1:8787/` | مراقبة الخدمات، `gpu.lock`، وتشغيل المسارات الدفعية (`3D Factory`, `SigLIP 2`, `CLAP`, `txtai`). |
| **البوابة الهجينة (Hybrid AI Gateway)** | `http://127.0.0.1:8788/health` | توجيه طلبات الوكلاء بين `Ollama (11434)` والسحابة مع `circuit breaker` و`cooldown`. |
| **ComfyUI (`Hunyuan3D-2.1 Paint`)** | `http://127.0.0.1:8188/` | إكساء PBR 360° للمجسمات ثلاثية الأبعاد على `RTX 5060 --lowvram`. |

---

## 2. هيكل المستودع (Repository Layout)

```text
G:\Games-dev\
├── START_STUDIO_ALL.bat          # نقطة التشغيل الموحدة للنظام
├── AutonomousPipeline\           # طبقة الأتمتة الحديثة (SDK 0.1.24 + Control Center + 3D Factory + Tests)
├── Assets\                       # مكتبة الأصول (3,131 أصل) + GALLERY.html + _Pipeline\ (knowledge.db + الخادم)
├── Tools\                        # الأدوات المدمجة (ComfyUI, Game-Asset-Manager, xatlas, UniRig, Material Maker...)
├── UnityAssetLab\                # مختبر Unity 6 (glTFast 6.10.1 + Unity-MCP 0.19.1 + StudioAutoPrefabImporter.cs)
├── Sandbox\                      # تجارب R&D المعزولة (L0_Sandbox)
└── docs\                         # التوثيق المعماري والذاكرة المؤسسية والأرشيف
```

---

## 3. الفهرس الرسمي للتوثيق (قاعدة الملفات الـ 7 المعتمدة)

> **قاعدة إلزامية لجميع الوكلاء والمطورين:** يُمنع إنشاء أي ملف `.md` جديد عشوائي في المشروع. عند إضافة أداة أو تعديل المعمارية أو تحديث الأولويات، يُحدَّث الملف المختص فقط من **الملفات الـ 7 المعتمدة** التالية:

1. **[AGENTS.md](file:///G:/Games-dev/AGENTS.md)** — الدستور الإلزامي، قاعدة التحقق الحرفية، وحدود الأمان والعتاد.
2. **[README.md](file:///G:/Games-dev/README.md)** *(هذا الملف)* — الفهرس الرئيسي والتشغيل السريع.
3. **[SYSTEM_TOOLS_INDEX.md](file:///G:/Games-dev/SYSTEM_TOOLS_INDEX.md)** — الخريطة الهندسية للأدوات، مسار التدفق، المدخلات/المخرجات، وشبكة الارتباط.
4. **[docs/ARCHITECTURE_AND_GOVERNANCE.md](file:///G:/Games-dev/docs/ARCHITECTURE_AND_GOVERNANCE.md)** — معمارية المسارات الثلاثة، سياسة الذكاء الهجين والنماذج المحلية، الحوكمة والأمان، مراحل النضج، والمعجم.
5. **[docs/ROADMAP_AND_TEMPLATES.md](file:///G:/Games-dev/docs/ROADMAP_AND_TEMPLATES.md)** — أولويات التطوير، قوالب التوسع والوكلاء (`SDK Station Template`)، وبنك الأفكار والعزل.
6. **[CHANGELOG.md](file:///G:/Games-dev/CHANGELOG.md)** — السجل الزمني الموحد للإصدارات والترحيلات والأرشفة.
7. **[docs/memory/MAIN_AGENT_LOG.md](file:///G:/Games-dev/docs/memory/MAIN_AGENT_LOG.md)** — الذاكرة التشغيلية الحية للوكلاء (`Semantic / Episodic / Procedural`).

- **الرسوم التفاعلية:** [ARCHITECTURE_VISUAL.html](file:///G:/Games-dev/Assets/ARCHITECTURE_VISUAL.html) | [PROJECT_ARCHITECTURE_EXPLAINER.html](file:///G:/Games-dev/docs/PROJECT_ARCHITECTURE_EXPLAINER.html)
- **التحقق السريع:**
  ```powershell
  & "G:\Games-dev\AutonomousPipeline\.venv\Scripts\python.exe" -m unittest discover -s "G:\Games-dev\AutonomousPipeline\tests" -v
  & "G:\Games-dev\AutonomousPipeline\.venv\Scripts\python.exe" "G:\Games-dev\AutonomousPipeline\supervisor.py" --once --no-llm
  ```
