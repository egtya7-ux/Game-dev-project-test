"""Canonical 4-Page Arabic-first Studio Dashboard with Frameless Stepper, Model Stats, Smart Inspector, Before/After Approval & Interactive ComfyUI Templates.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE
"""

from __future__ import annotations

UNIFIED_HTML_PAGE = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>استوديو Games-dev — لوحة التحكم الموحّدة</title>
<style>
  :root {
    --bg: #0e1014;
    --panel: #151820;
    --panel-2: #1b1f29;
    --border: #262b36;
    --border-strong: #3a4152;
    --text: #f2f4f8;
    --muted: #98a1b2;
    --dim: #6e7787;
    --btn-bg: #202531;
    --btn-primary-bg: #f2f4f8;
    --btn-primary-text: #0e1014;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; background: var(--bg); color: var(--text); font-family: "Cairo", "Tajawal", "Segoe UI", Tahoma, Arial, sans-serif; line-height: 1.6; }
  body { display: flex; min-height: 100vh; }

  .sidebar {
    width: 248px; flex-shrink: 0; background: #11141b; border-left: 1px solid var(--border);
    padding: 22px 14px; display: flex; flex-direction: column; gap: 6px;
    position: sticky; top: 0; height: 100vh;
  }
  .brand { padding: 0 10px 16px; border-bottom: 1px solid var(--border); margin-bottom: 8px; }
  .brand-title { font-size: 16px; font-weight: 700; color: var(--text); }
  .brand-sub { font-size: 12px; color: var(--muted); margin-top: 2px; }

  .nav-btn {
    width: 100%; text-align: right; background: transparent; border: 1px solid transparent;
    color: var(--muted); padding: 10px 12px; border-radius: 8px; cursor: pointer;
    font-size: 14px; font-family: inherit; transition: background 0.12s, color 0.12s;
  }
  .nav-btn:hover { background: var(--panel); color: var(--text); }
  .nav-btn.active { background: var(--panel-2); border-color: var(--border-strong); color: var(--text); font-weight: 600; }

  .sidebar-footer { margin-top: auto; padding-top: 14px; border-top: 1px solid var(--border); display: flex; flex-direction: column; gap: 8px; }

  .main { flex: 1; min-width: 0; padding: 24px 30px; max-width: 1440px; margin: 0 auto; width: 100%; overflow-x: hidden; }
  .section { display: none; }
  .section.active { display: block; }

  .page-head { margin-bottom: 18px; padding-bottom: 14px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: flex-end; gap: 14px; flex-wrap: wrap; }
  .page-title { font-size: 22px; font-weight: 700; margin: 0; }
  .page-desc { font-size: 13.5px; color: var(--muted); margin: 4px 0 0; max-width: 820px; }

  .grid-4 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }
  .grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
  .grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }

  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 16px 18px; min-width: 0; }
  .card-title { font-size: 15px; font-weight: 700; margin: 0 0 6px; }
  .kpi-label { font-size: 12px; color: var(--muted); }
  .kpi-val { font-size: 22px; font-weight: 700; margin-top: 4px; color: var(--text); }

  .btn-row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .btn {
    background: var(--btn-bg); color: var(--text); border: 1px solid var(--border);
    padding: 7px 12px; border-radius: 8px; cursor: pointer; font-size: 12.5px;
    font-family: inherit; text-decoration: none; display: inline-flex; align-items: center; gap: 6px;
  }
  .btn:hover { border-color: var(--border-strong); background: #262c3a; }
  .btn.primary { background: var(--btn-primary-bg); color: var(--btn-primary-text); border-color: var(--btn-primary-bg); font-weight: 600; }
  .btn.primary:hover { background: #dce0e8; }
  .btn.sm { padding: 5px 9px; font-size: 11.5px; }

  .muted { color: var(--muted); font-size: 13px; }
  .meta-line { font-size: 12px; color: var(--muted); margin-top: 6px; }
  .tag { font-size: 11px; color: var(--text); border: 1px solid var(--border-strong); background: var(--bg); border-radius: 6px; padding: 2px 8px; display: inline-block; }

  .meter { height: 7px; background: #232834; border-radius: 99px; overflow: hidden; margin-top: 8px; }
  .meter > div { height: 100%; background: #e2e7f0; transition: width 0.25s ease; }

  .notice { background: var(--panel-2); border: 1px solid var(--border-strong); border-radius: 8px; padding: 10px 14px; font-size: 13px; color: var(--text); margin-bottom: 14px; display: none; }
  .notice.show { display: block; }

  .field { margin-bottom: 10px; }
  .field label { display: block; font-size: 12px; color: var(--muted); margin-bottom: 4px; }
  input[type=text], input[type=search], input[type=number], textarea, select {
    width: 100%; background: var(--bg); color: var(--text); border: 1px solid var(--border);
    padding: 8px 11px; border-radius: 8px; font-size: 13px; font-family: inherit;
  }
  textarea { resize: vertical; min-height: 62px; }
  input[type=file] { width: 100%; background: var(--bg); color: var(--muted); border: 1px dashed var(--border-strong); padding: 7px; border-radius: 8px; font-size: 12px; }

  .svc-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; padding: 11px 0; border-bottom: 1px solid var(--border); }
  .svc-row:last-child { border-bottom: none; }
  .svc-name { font-size: 14px; font-weight: 700; }
  .svc-desc { font-size: 12px; color: var(--muted); }
  .svc-state { font-size: 12px; font-weight: 600; color: var(--text); margin-left: 8px; }

  /* Repair Inventory Cards */
  .repair-card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px; display: flex; gap: 14px; align-items: flex-start; margin-bottom: 12px; }
  .repair-thumb { width: 112px; height: 112px; flex-shrink: 0; border-radius: 8px; object-fit: contain; background: #090b0f; border: 1px solid var(--border); }
  .repair-body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 8px; }

  /* Interactive ComfyUI Template Cards (Animated WebP + Compare Slider + Hover Dissolve + Audio) */
  .tpl-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
  .tpl-card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; overflow: hidden; display: flex; flex-direction: column; }
  .tpl-media { position: relative; width: 100%; aspect-ratio: 16 / 10; background: #090b0f; overflow: hidden; border-bottom: 1px solid var(--border); }
  .tpl-media img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; display: block; }
  .tpl-media.hover-dissolve img.img-after { opacity: 0; transition: opacity 0.35s ease; }
  .tpl-media.hover-dissolve:hover img.img-after { opacity: 1; }
  .tpl-media.compare-box img.img-after { clip-path: inset(0 0 0 50%); }
  .tpl-compare-range { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: ew-resize; z-index: 4; }
  .tpl-compare-line { position: absolute; top: 0; bottom: 0; left: 50%; width: 2px; background: rgba(242,244,248,0.85); pointer-events: none; z-index: 3; }
  .tpl-audio-box { width: 100%; aspect-ratio: 16 / 10; background: #0b0e14; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; padding: 12px; border-bottom: 1px solid var(--border); }
  .tpl-body { padding: 11px 13px; display: flex; flex-direction: column; gap: 6px; flex: 1; }

  /* Frameless In-Page Overlay Modal (Stepper + Model Stats + Before/After Approval) */
  .overlay {
    position: fixed; inset: 0; background: rgba(7, 9, 13, 0.84); backdrop-filter: blur(8px);
    display: none; align-items: center; justify-content: center; z-index: 1000; padding: 24px;
  }
  .overlay.open { display: flex; }
  .modal-sheet {
    width: 100%; max-width: 820px; max-height: 90vh; overflow-y: auto;
    background: var(--panel); border: 1px solid var(--border-strong); border-radius: 14px;
    padding: 24px 26px; box-shadow: 0 24px 80px rgba(0,0,0,0.65);
  }
  .modal-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; padding-bottom: 14px; border-bottom: 1px solid var(--border); margin-bottom: 16px; }
  .step-item { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 10px 12px; background: var(--bg); border: 1px solid var(--border); border-radius: 8px; margin-bottom: 8px; font-size: 13px; }
  .step-item.done { border-color: var(--border-strong); color: var(--text); }
  .step-item.running { border-color: #f2f4f8; background: var(--panel-2); }
  .stats-strip { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-top: 8px; }
  .stat-cell { background: var(--bg); border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; }
  .stat-cell .k { font-size: 11px; color: var(--muted); }
  .stat-cell .v { font-size: 13px; font-weight: 700; margin-top: 2px; }
  .reminder-box { background: var(--panel-2); border: 1px solid var(--border-strong); border-radius: 8px; padding: 10px 14px; font-size: 12.5px; margin-bottom: 14px; }
  .ba-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 14px; }
  .ba-box { background: var(--bg); border: 1px solid var(--border); border-radius: 10px; padding: 12px; text-align: center; }
  .ba-box img { max-width: 100%; max-height: 260px; object-fit: contain; border-radius: 8px; background: #090b0f; margin-top: 8px; }

  @media (max-width: 1200px) { .tpl-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } .grid-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
  @media (max-width: 860px) {
    body { flex-direction: column; }
    .sidebar { width: 100%; height: auto; position: static; border-left: none; border-bottom: 1px solid var(--border); }
    .main { padding: 16px; }
    .grid-4, .grid-3, .grid-2, .tpl-grid, .ba-grid, .stats-strip { grid-template-columns: 1fr; }
    .repair-card { flex-direction: column; }
  }
</style>
</head>
<body>

<aside class="sidebar">
  <div class="brand">
    <div class="brand-title">استوديو Games-dev</div>
    <div class="brand-sub">لوحة التوليد والترميم الموحّدة</div>
  </div>
  <button class="nav-btn active" data-tab="repair" onclick="showTab('repair')">1. الترميم وإصلاح المكتبة</button>
  <button class="nav-btn" data-tab="generate" onclick="showTab('generate')">2. صفحة التوليد والذكاء</button>
  <button class="nav-btn" data-tab="templates" onclick="showTab('templates')">3. قوالب ComfyUI</button>
  <button class="nav-btn" data-tab="services" onclick="showTab('services')">4. كل الخدمات والأدوات وMCP</button>

  <div class="sidebar-footer">
    <button class="btn primary" onclick="svcAction('start', 'all')">تشغيل جميع الخدمات</button>
    <a class="btn" href="http://127.0.0.1:8765/GALLERY.html" target="_blank">فتح معرض الأصول (3,131)</a>
    <button class="btn" onclick="refreshAll()">تحديث الحالة</button>
  </div>
</aside>

<main class="main">
  <div id="notice" class="notice"></div>

  <!-- 1. صفحة الترميم وإصلاح عناصر المكتبة -->
  <section id="tab-repair" class="section active">
    <div class="page-head">
      <div>
        <h1 class="page-title">ترميم وإصلاح عناصر المكتبة</h1>
        <p class="page-desc">فحص ذكي للمجلدات يكشف السبب الحقيقي، يميّز العناصر التي تملك خامات وهياكل أصلية، ويعرض لك مقارنة (قبل / بعد) لتعتمد الاستبدال بنفسك دون تعديل تلقائي.</p>
      </div>
      <div class="btn-row">
        <button class="btn" onclick="loadRepairInventory()">تحديث الجرد</button>
      </div>
    </div>

    <div class="grid-4">
      <div class="card" style="cursor:pointer;" onclick="setRepairFilter('flagged')"><div class="kpi-label">مبلّغ عنها بعلامة</div><div class="kpi-val" id="cnt-flagged">—</div></div>
      <div class="card" style="cursor:pointer;" onclick="setRepairFilter('needs_pbr')"><div class="kpi-label">تحتاج إكساء (PBR)</div><div class="kpi-val" id="cnt-pbr">—</div></div>
      <div class="card" style="cursor:pointer;" onclick="setRepairFilter('needs_rig')"><div class="kpi-label">شخصيات بدون هيكل</div><div class="kpi-val" id="cnt-rig">—</div></div>
      <div class="card" style="cursor:pointer;" onclick="setRepairFilter('needs_cleanup')"><div class="kpi-label">مجسمات للتنظيف والضغط</div><div class="kpi-val" id="cnt-clean">—</div></div>
    </div>

    <div class="card" style="margin-bottom:16px;">
      <div class="grid-3" style="margin-bottom:0;">
        <input id="rep-q" type="search" placeholder="ابحث عن أي عنصر بالاسم أو الوصف..." oninput="loadRepairInventory()" />
        <select id="rep-source" onchange="loadRepairInventory()">
          <option value="all_issues">كل العناصر التي تحتاج فحصاً أو ترميماً</option>
          <option value="flagged">العناصر المبلّغ عنها بعلامة فقط</option>
          <option value="needs_pbr">العناصر التي تحتاج إكساء (PBR)</option>
          <option value="needs_rig">الشخصيات التي تحتاج هيكل (Rig)</option>
          <option value="needs_cleanup">المجسمات التي تحتاج تنظيف وتنعيم وتحسين</option>
          <option value="needs_maskmap">الخامات الأصلية (دمج URP MaskMap)</option>
          <option value="all">كل عناصر المكتبة (اختيار يدوي)</option>
        </select>
        <button class="btn" onclick="loadRepairInventory()">فحص وتحديث</button>
      </div>
    </div>

    <div id="pending-jobs-section" class="card" style="margin-top:16px;display:none;">
      <div class="card-title">الوظائف المنتهية بانتظار اعتمادك</div>
      <div class="muted" style="margin-bottom:10px;">هذه الوظائف اكتملت وتنتظر اعتمادك قبل استبدال الملف الأصلي وتحديث المكتبة. لا يتم أي تعديل تلقائي بدون اعتمادك.</div>
      <div id="pending-jobs-list"></div>
    </div>

    <div id="linked-asset-3d-card" class="card" style="display:none;margin-bottom:16px;">
      <div class="card-title">معاينة الأصل المرتبط</div>
      <div class="muted" id="linked-asset-3d-title">سيظهر هنا اسم الأصل ورقمه</div>
      <div class="btn-row" style="margin-top:8px;"><a id="linked-asset-gallery-link" class="btn sm" target="_blank" rel="noopener noreferrer">فتح الأصل في المعرض مع الاحتفاظ بسياق العملية</a></div>
      <div id="linked-asset-3d-status" class="meta-line">بانتظار تحميل المعاينة...</div>
      <div id="linked-asset-3d-viewport" style="width:100%;min-height:360px;margin-top:10px;background:#090b0f;border:1px solid var(--border);border-radius:10px;overflow:hidden;display:flex;align-items:center;justify-content:center;"></div>
    </div>
    <div id="repair-list">جاري جرد وتصنيف عناصر المكتبة...</div>
  </section>

  <!-- 2. صفحة التوليد والذكاء -->
  <section id="tab-generate" class="section">
    <div class="page-head">
      <div>
        <h1 class="page-title">صفحة التوليد والذكاء المحلي والسحابي</h1>
        <p class="page-desc">اختر النموذج المنفّذ واطّلع على دقته والوقت التقريبي والقدرة المطلوبة قبل التشغيل، وتابع الخطوات الحقيقية لحظة بلحظة.</p>
      </div>
      <div class="btn-row">
        <button class="btn" onclick="svcAction('start', 'comfyui')">تشغيل ComfyUI</button>
        <button class="btn" onclick="svcAction('start', 'localai')">تشغيل LocalAI</button>
        <button class="btn" onclick="comfyFree()">تفريغ VRAM</button>
      </div>
    </div>

    <div class="grid-2">
      <!-- 1. توليد صور -->
      <div class="card">
        <div class="card-title">توليد صور ومراجع وخامات جديدة</div>
        <div class="field">
          <label>اختر النموذج المنفّذ</label>
          <select id="gen-img-model" onchange="renderModelStats('image_gen', this.value, 'gen-img-stats')"></select>
          <div id="gen-img-stats" class="stats-strip"></div>
        </div>
        <div class="field"><label>وصف الصورة أو الخامة</label><textarea id="img-prompt" placeholder="مثال: stylized sci-fi metal crate, game asset, studio lighting"></textarea></div>
        <button class="btn primary" onclick="launchImageGenModal()">توليد الصورة الآن</button>
      </div>

      <!-- 2. LocalAI & السحابة -->
      <div class="card">
        <div class="card-title">الذكاء اللغوي (LocalAI على الرام + السحابة)</div>
        <div class="field">
          <label>اختر النموذج المنفّذ من LocalAI أو Ollama (بما في ذلك النماذج السحابية المسجلة في LocalAI)</label>
          <select id="gen-llm-model" onchange="renderModelStats('llm_analysis', this.value, 'gen-llm-stats')"></select>
          <div id="gen-llm-stats" class="stats-strip"></div>
        </div>
        <div class="btn-row" style="margin-bottom:8px;">
          <button class="btn sm" onclick="loadModelCatalog()">تحديث قائمة النماذج المتاحة</button>
          <span class="meta-line" id="gen-llm-state">يتم اكتشاف النماذج من المزودات...</span>
        </div>
        <div class="field"><label>اكتب أمراً أو سؤالاً</label><textarea id="localai-prompt" placeholder="مثال: اقترح إعدادات إضاءة وخامات URP لمشهد لعبة واقعي"></textarea></div>
        <button class="btn primary" onclick="launchLlmModal()">تشغيل الآن</button>
        <div class="meta-line" id="localai-status-line">جاري الفحص...</div>
      </div>

      <!-- 3. إكساء 360° PBR -->
      <div class="card">
        <div class="card-title">إكساء وتلوين مجسمات PBR (Hunyuan3D-2.1)</div>
        <div class="field">
          <label>اختر دقة النموذج المنفّذ</label>
          <select id="gen-pbr-model" onchange="renderModelStats('pbr_paint', this.value, 'gen-pbr-stats')"></select>
          <div id="gen-pbr-stats" class="stats-strip"></div>
        </div>
        <div class="field"><label>صورة مرجعية (PNG / JPG)</label><input id="pbr-img" type="file" accept="image/*" /></div>
        <div class="field"><label>ملف مجسم (GLB / OBJ / FBX)</label><input id="pbr-mesh" type="file" accept=".glb,.obj,.fbx" /></div>
        <button class="btn primary" onclick="launchManualPbrModal()">بدء الإكساء الآن</button>
      </div>

      <!-- 4. بوابة الذكاء -->
      <div class="card">
        <div class="card-title">بوابة الذكاء (المزودات المحلية والسحابية الفعلية)</div>
        <div class="muted" style="margin-bottom:8px;">حالة المزودات الفعلية المربوطة على المنفذ `8788`.</div>
        <div id="gateway-providers" class="muted">جاري الفحص...</div>
      </div>
    </div>
  </section>

  <!-- 3. قوالب ComfyUI التفاعلية -->
  <section id="tab-templates" class="section">
    <div class="page-head">
      <div>
        <h1 class="page-title">قوالب ComfyUI المحلية والمجانية (بالمعاينات التفاعلية)</h1>
        <p class="page-desc" id="tpl-summary">جاري تحميل جميع القوالب المجانية مع صورها المتحركة ومقارنات قبل/بعد التفاعلية...</p>
      </div>
      <button class="btn" onclick="loadTemplates()">تحديث</button>
    </div>

    <div class="card" style="margin-bottom:16px;">
      <div class="grid-3" style="margin-bottom:0;">
        <input id="tpl-q" type="search" placeholder="ابحث في 274 قالباً مجانياً..." oninput="loadTemplates()" />
        <select id="tpl-cat" onchange="loadTemplates()"><option value="all">جميع الأقسام</option></select>
        <select id="tpl-access" onchange="loadTemplates()">
          <option value="all">الكل (مجاني فقط)</option>
          <option value="local_free">مجاني — يعمل محلياً 100%</option>
          <option value="free_signup">مجاني — يتطلب تسجيل حساب مجاني</option>
        </select>
      </div>
    </div>

    <div id="tpl-grid" class="tpl-grid">جاري تحميل القوالب...</div>
  </section>

  <!-- 4. كل الخدمات والأدوات وMCP -->
  <section id="tab-services" class="section">
    <div class="page-head">
      <div>
        <h1 class="page-title">جميع الخدمات والأدوات وخوادم MCP</h1>
        <p class="page-desc">تشغيل وإيقاف جميع الخدمات والبرامج ومراقبة الموارد الحية.</p>
      </div>
      <div class="btn-row">
        <button class="btn primary" onclick="svcAction('start', 'all')">تشغيل جميع الخدمات</button>
        <button class="btn" onclick="svcAction('stop', 'all')">إيقاف خدمات الاستوديو</button>
      </div>
    </div>

    <div class="grid-4">
      <div class="card"><div class="kpi-label">الخدمات النشطة</div><div class="kpi-val" id="kpi-svcs">—</div></div>
      <div class="card"><div class="kpi-label">مكتبة الأصول</div><div class="kpi-val" id="kpi-assets">—</div></div>
      <div class="card"><div class="kpi-label">كرت الشاشة المتاح</div><div class="kpi-val" id="kpi-vram">—</div><div class="meter"><div id="bar-vram" style="width:0%"></div></div></div>
      <div class="card"><div class="kpi-label">الرام المتاح (32GB)</div><div class="kpi-val" id="kpi-ram">—</div><div class="meter"><div id="bar-ram" style="width:0%"></div></div></div>
    </div>

    <div class="grid-2">
      <div class="card"><div class="card-title">الخدمات والبرامج</div><div id="services-list">جاري التحميل...</div></div>
      <div class="card">
        <div class="card-title">خوادم MCP والإضافات والمهارات</div>
        <div class="svc-row"><div><div class="svc-name">Blender 5.3 + Blenderwright MCP (9876)</div><div class="svc-desc">7 إضافات: Rigify · MPFB · Mio3 UV · Node Wrangler · Bool Tool · Cell Fracture · Sapling</div></div><button class="btn sm" onclick="svcAction('start','blender')">فتح Blender</button></div>
        <div class="svc-row"><div><div class="svc-name">Unity 6 + Unity MCP (7800/7801) + مهارات using-unity</div><div class="svc-desc">5 حزم في UnityAssetLab: Animation Rigging · VFX Graph · Behavior · Terrain Tools · Addressables</div></div><button class="btn sm" onclick="svcAction('start','unity')">فتح Unity</button></div>
        <div class="svc-row"><div><div class="svc-name">Visual Studio 2026 MCP (3001)</div><div class="svc-desc">تحليل وبناء وتصحيح كود C# في UnityAssetLab.slnx</div></div><span class="tag">MCP</span></div>
        <div class="svc-row"><div><div class="svc-name">F3D + gltf-transform + UniRig + AutoRemesher</div><div class="svc-desc">أدوات الفحص والتصوير والضغط والهياكل المثبتة</div></div><span class="tag">جاهز</span></div>
      </div>
    </div>
  </section>
</main>

<!-- Frameless In-Page Overlay Modal (Smart Inspector / Model Selector / Real Stepper / Before-After Approval) -->
<div id="exec-modal" class="overlay" onclick="if(event.target.id==='exec-modal') closeModal()">
  <div class="modal-sheet">
    <div class="modal-head">
      <div>
        <div class="card-title" id="modal-title" style="font-size:18px;margin:0;">نافذة التنفيذ والمراجعة</div>
        <div class="muted" id="modal-sub" style="margin-top:2px;"></div>
      </div>
      <button class="btn sm" onclick="closeModal()">إغلاق ✕</button>
    </div>
    <div id="modal-reminder" class="reminder-box" style="display:none;"></div>
    <div id="modal-config"></div>
    <div id="modal-steps"></div>
    <div id="modal-review"></div>
  </div>
</div>

<script>
let MODEL_CATALOG = {};
let pollTimer = null;
let elapsedTimer = null;
let jobStartTs = 0;

function notify(msg) {
  const el = document.getElementById('notice');
  el.textContent = msg;
  el.classList.add('show');
  setTimeout(() => el.classList.remove('show'), 7000);
}

async function loadPendingJobs() {
  try {
    const r = await fetch('/api/jobs/recent');
    const d = await r.json();
    const jobs = (d.jobs || []).filter(j => j.status === 'awaiting_approval' && j.asset_id);
    const section = document.getElementById('pending-jobs-section');
    const list = document.getElementById('pending-jobs-list');
    if (!section || !list) return;
    if (!jobs.length) { section.style.display = 'none'; return; }
    section.style.display = 'block';
    list.innerHTML = jobs.map(j => {
      const first = (j.outputs || [])[0] || {};
      return `<div style="border:1px solid var(--border);border-radius:10px;padding:12px;margin-bottom:10px;background:var(--bg);">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <div>
            <div style="font-weight:700;">${(j.title_ar || j.task_type || '')} — ${j.id}</div>
            <div class="muted" style="font-size:12px;">${j.stage_ar || ''}</div>
            <div class="muted" style="font-size:11px;">الأصل: ${j.asset_id} · الملف الجديد: ${first.filename || '—'} ${first.note ? '· ' + first.note : ''}</div>
          </div>
          <div class="btn-row">
            <button class="btn primary" onclick="approvePendingJob('${j.id}')">✓ اعتماد النتيجة واستبدال الملف وتحديث المكتبة</button>
            <button class="btn" onclick="discardPendingJob('${j.id}')">تجاهل</button>
          </div>
        </div>
      </div>`;
    }).join('');
  } catch (e) {
    const section = document.getElementById('pending-jobs-section');
    if (section) section.style.display = 'none';
  }
}

async function approvePendingJob(jid) {
  notify('جاري اعتماد النتيجة وتحديث المكتبة...');
  const r = await fetch(`/api/jobs/${encodeURIComponent(jid)}/approve`, { method: 'POST' });
  const d = await r.json().catch(() => ({}));
  notify(d.message || (d.ok ? 'تم الاعتماد بنجاح.' : 'تعذر الاعتماد.'));
  loadPendingJobs();
  loadRepairInventory();
}

async function discardPendingJob(jid) {
  const r = await fetch(`/api/jobs/${encodeURIComponent(jid)}/discard`, { method: 'POST' });
  const d = await r.json().catch(() => ({}));
  notify(d.message || 'تم تجاهل النتيجة.');
  loadPendingJobs();
}

function showTab(name) {
  document.querySelectorAll('.section').forEach(s => s.classList.remove('active'));
  document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + name)?.classList.add('active');
  document.querySelector(`.nav-btn[data-tab="${name}"]`)?.classList.add('active');
  if (name === 'repair') { loadRepairInventory(); loadPendingJobs(); }
  if (name === 'templates' && !window._tplLoaded) loadTemplates();
  if (name === 'services' || name === 'generate') refreshAll();
}

const _ccViewerScripts = new Map();
function loadViewerScript(src, isModule = false) {
  if (_ccViewerScripts.has(src)) return _ccViewerScripts.get(src);
  const promise = new Promise((resolve, reject) => {
    const script = document.createElement('script');
    if (isModule) script.type = 'module';
    script.src = src;
    script.onload = resolve;
    script.onerror = () => { script.remove(); _ccViewerScripts.delete(src); reject(new Error('تعذر تحميل مكتبة المعاينة')); };
    document.head.appendChild(script);
  });
  _ccViewerScripts.set(src, promise);
  return promise;
}
async function loadLinkedAsset3DViewer(assetId, assetName) {
  const card = document.getElementById('linked-asset-3d-card');
  const title = document.getElementById('linked-asset-3d-title');
  const status = document.getElementById('linked-asset-3d-status');
  const viewport = document.getElementById('linked-asset-3d-viewport');
  const galleryLink = document.getElementById('linked-asset-gallery-link');
  if (!card || !assetId) return;
  card.style.display = 'block';
  title.textContent = (assetName || assetId) + ' · ' + assetId;
  const linkedContext = window.STUDIO_LINK_CONTEXT || {};
  const galleryQuery = new URLSearchParams({ asset: assetId });
  if (linkedContext.correlation_id) galleryQuery.set('correlation_id', linkedContext.correlation_id);
  if (galleryLink) galleryLink.href = 'http://127.0.0.1:8765/GALLERY.html?' + galleryQuery.toString();
  status.textContent = 'جارٍ البحث عن ملف النموذج وتحميل المعاينة...';
  viewport.replaceChildren();
  try {
    const galleryBase = 'http://127.0.0.1:8765';
    const response = await fetch(galleryBase + '/api/model-file?asset_id=' + encodeURIComponent(assetId));
    const data = await response.json();
    if (!response.ok || !data.ok || !data.rel_url) {
      status.textContent = 'لم يُعثر على ملف 3D صالح لهذا الأصل. راجع ملفات الأصل في المعرض.';
      return;
    }
    const modelUrl = galleryBase + '/' + String(data.rel_url).split('/').map(encodeURIComponent).join('/');
    const ext = String(data.ext || data.filename || '').toLowerCase().split('.').pop();
    status.textContent = 'جارٍ تحميل ' + (data.filename || 'ملف النموذج') + '...';
    if (ext === 'glb' || ext === 'gltf') {
      if (!customElements.get('model-viewer')) {
        await loadViewerScript('https://ajax.googleapis.com/ajax/libs/model-viewer/3.5.0/model-viewer.min.js', true);
        await customElements.whenDefined('model-viewer');
      }
      const viewer = document.createElement('model-viewer');
      viewer.setAttribute('src', modelUrl);
      viewer.setAttribute('camera-controls', '');
      viewer.setAttribute('auto-rotate', '');
      viewer.setAttribute('shadow-intensity', '1');
      viewer.setAttribute('environment-image', 'neutral');
      viewer.style.cssText = 'width:100%;height:420px;background:#0f172a;';
      viewport.appendChild(viewer);
      viewer.addEventListener('load', () => { status.textContent = 'تم تحميل النموذج وخاماته: ' + data.filename; }, { once:true });
      viewer.addEventListener('error', () => { status.textContent = 'تعذر عرض النموذج: ' + data.filename + '. تحقق من سلامة الملف.'; }, { once:true });
    } else {
      if (!window.OV) await loadViewerScript('https://cdn.jsdelivr.net/npm/online-3d-viewer@0.15.0/build/engine/o3dv.min.js');
      if (!window.OV) throw new Error('3D_VIEWER_LIBRARY_UNAVAILABLE');
      const viewer = new OV.EmbeddedViewer(viewport, {
        backgroundColor: new OV.RGBAColor(15, 23, 42, 255),
        defaultColor: new OV.RGBColor(180, 190, 205),
        edgeSettings: new OV.EdgeSettings(false, new OV.RGBColor(0, 0, 0), 1)
      });
      viewer.LoadModelFromUrlList([modelUrl]);
      status.textContent = 'عارض Online3DViewer يحمل ' + data.filename + '؛ قد يستغرق العرض لحظات.';
    }
  } catch (error) {
    status.textContent = 'تعذر تحميل معاينة الأصل: ' + String(error.message || error);
  }
}

function setRepairFilter(src) {
  document.getElementById('rep-source').value = src;
  loadRepairInventory();
}

function openModal(title, sub) {
  document.getElementById('modal-title').textContent = title;
  document.getElementById('modal-sub').textContent = sub || '';
  document.getElementById('modal-reminder').style.display = 'none';
  document.getElementById('modal-config').innerHTML = '';
  document.getElementById('modal-steps').innerHTML = '';
  document.getElementById('modal-review').innerHTML = '';
  document.getElementById('exec-modal').classList.add('open');
}

function closeModal() {
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  if (elapsedTimer) { clearInterval(elapsedTimer); elapsedTimer = null; }
  document.getElementById('exec-modal').classList.remove('open');
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[ch]));
}

function withJobContext(payload, operation) {
  const linked = window.STUDIO_LINK_CONTEXT || {};
  const assetId = payload.asset_id || '';
  const isLinkedAsset = Boolean(assetId && linked.asset_id && assetId === linked.asset_id);
  const sourcePage = isLinkedAsset ? (linked.source_page || 'asset_library') : 'command_center';
  const correlationId = isLinkedAsset ? (linked.correlation_id || '') : '';
  const approvalState = assetId ? 'pending' : 'not_required';
  const enriched = {
    ...payload,
    source_page: sourcePage,
    operation: operation || 'studio_operation',
    correlation_id: correlationId,
    dry_run: false,
    approval_state: approvalState
  };
  if (assetId) {
    enriched.asset_context = {
      asset_id: assetId,
      asset_name: isLinkedAsset ? (linked.asset_name || '') : '',
      source_page: sourcePage,
      operation: enriched.operation,
      correlation_id: correlationId,
      dry_run: false,
      approval_state: approvalState
    };
  }
  return enriched;
}

function renderModelStats(catKey, modelId, targetElId) {
  const list = MODEL_CATALOG[catKey] || [];
  const m = list.find(x => x.id === modelId) || list[0];
  const el = document.getElementById(targetElId);
  if (!m || !el) return;
  el.innerHTML = `
    <div class="stat-cell"><div class="k">الدقة المتوقعة</div><div class="v">${m.accuracy_ar}</div></div>
    <div class="stat-cell"><div class="k">الوقت التقريبي</div><div class="v">${m.est_time_ar}</div></div>
    <div class="stat-cell"><div class="k">القدرة المطلوبة</div><div class="v">${m.resource_req_ar}</div></div>
  `;
}

async function loadModelCatalog() {
  const stateEl = document.getElementById('gen-llm-state');
  try {
    const r = await fetch('/api/models/catalog');
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    MODEL_CATALOG = d.catalog || {};

    [['image_gen', 'gen-img-model', 'gen-img-stats'],
     ['llm_analysis', 'gen-llm-model', 'gen-llm-stats'],
     ['pbr_paint', 'gen-pbr-model', 'gen-pbr-stats']].forEach(([cat, selId, statId]) => {
      const sel = document.getElementById(selId);
      if (!sel) return;
      const models = MODEL_CATALOG[cat] || [];
      sel.disabled = models.length === 0;
      sel.innerHTML = models.length
        ? models.map(m => `<option value="${escapeHtml(m.id)}">${escapeHtml(m.name_ar)}</option>`).join('')
        : '<option value="">لا توجد نماذج متاحة</option>';
      if (sel.value) renderModelStats(cat, sel.value, statId);
    });

    const sources = d.model_sources || {};
    const sourceSummary = ['localai', 'ollama'].map(provider => {
      const source = sources[provider] || {};
      const label = provider === 'localai' ? 'LocalAI' : 'Ollama';
      if (source.error) return `${label}: تعذر قراءة النماذج`;
      return `${label}: ${source.running ? source.model_count + ' نموذج' : 'متوقف'}`;
    });
    if (stateEl) {
      stateEl.textContent = sourceSummary.join(' · ') +
        (MODEL_CATALOG.llm_analysis?.length ? ` · الإجمالي: ${MODEL_CATALOG.llm_analysis.length}` : ' · لا توجد نماذج قابلة للاختيار');
    }
  } catch (error) {
    MODEL_CATALOG = MODEL_CATALOG || {};
    const select = document.getElementById('gen-llm-model');
    if (select) {
      select.disabled = true;
      select.innerHTML = '<option value="">تعذر تحميل قائمة النماذج</option>';
    }
    if (stateEl) stateEl.textContent = `تعذر تحديث الكتالوج: ${escapeHtml(error.message || error)}`;
  }
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

async function svcAction(action, id) {
  notify('جاري تنفيذ الأمر...');
  const r = await fetch(`/api/svc/${action}/${id}`, { method: 'POST' });
  const d = await r.json();
  notify(d.message || (d.ok ? 'تم التنفيذ.' : 'تعذر التنفيذ.'));
  setTimeout(refreshAll, 1400);
}

async function comfyFree() {
  const r = await fetch('/api/unified/comfy-free', { method: 'POST' });
  const d = await r.json();
  notify(d.ok ? 'تم تفريغ ذاكرة كرت الشاشة.' : 'تعذر تفريغ الذاكرة.');
}

function formatSec(s) {
  const mm = String(Math.floor(s / 60)).padStart(2, '0');
  const ss = String(s % 60).padStart(2, '0');
  return `${mm}:${ss}`;
}

function trackJobInModal(jobId, beforePreviewFallback = '') {
  jobStartTs = Date.now();
  if (pollTimer) clearInterval(pollTimer);
  if (elapsedTimer) clearInterval(elapsedTimer);

  const renderSteps = (j) => {
    const elapsed = Math.floor((Date.now() - jobStartTs) / 1000);
    const steps = j.steps && j.steps.length ? j.steps : [
      { title: 'تجهيز الملفات والموارد', status: (j.progress || 0) >= 20 ? 'done' : 'running' },
      { title: j.stage_ar || 'تشغيل النموذج والمعالجة الفعلية', status: (j.status === 'done' || j.status === 'awaiting_approval') ? 'done' : (j.status === 'error' ? 'error' : 'running') },
      { title: 'تجهيز النتيجة للمراجعة (قبل / بعد)', status: (j.status === 'done' || j.status === 'awaiting_approval') ? 'done' : 'pending' },
    ];
    document.getElementById('modal-steps').innerHTML = `
      <div style="display:flex;justify-content:space-between;font-size:13px;margin-bottom:8px;">
        <span>${j.stage_ar || 'جاري التنفيذ...'}</span>
        <span>الزمن الفعلي: <b>${formatSec(elapsed)}</b> · ${j.progress || 0}%</span>
      </div>
      <div class="meter" style="margin-bottom:12px;"><div style="width:${j.progress || 0}%"></div></div>
      ${steps.map(st => `
        <div class="step-item ${st.status}">
          <span>${st.status === 'done' ? '✓' : st.status === 'running' ? '●' : st.status === 'error' ? '✕' : '○'} ${st.title}</span>
          <span class="muted">${st.status === 'done' ? 'مكتمل' : st.status === 'running' ? 'قيد التنفيذ الآن' : st.status === 'error' ? 'توقف بخطأ' : 'في الانتظار'}</span>
        </div>
      `).join('')}
    `;
  };

  let lastJob = { progress: 5, stage_ar: 'بدء التشغيل...' };
  elapsedTimer = setInterval(() => { if (lastJob.status === 'running' || !lastJob.status) renderSteps(lastJob); }, 1000);

  const tick = async () => {
    try {
      const r = await fetch('/api/jobs/' + encodeURIComponent(jobId));
      const j = await r.json();
      lastJob = j;
      renderSteps(j);

      if (j.status === 'done' || j.status === 'awaiting_approval' || j.status === 'error') {
        clearInterval(pollTimer); pollTimer = null;
        clearInterval(elapsedTimer); elapsedTimer = null;

        if (j.status === 'error') {
          document.getElementById('modal-review').innerHTML = `<div class="reminder-box">تعذر الإكمال: ${j.error || j.stage_ar}</div>`;
          return;
        }

        const beforeUrl = (j.before_info && j.before_info.preview_url) || beforePreviewFallback || '';
        const beforeLabel = (j.before_info && j.before_info.label) || 'النسخة الحالية في المكتبة';
        const firstOut = (j.outputs || [])[0];
        const canApprove = Boolean(j.asset_id && firstOut);

        let reviewHtml = '';
        if (j.report && j.report.ai_vision_ar && !firstOut?.is_image) {
          reviewHtml += `<div class="card" style="margin-top:12px;background:var(--bg);"><div class="card-title">${j.report.verdict_ar || 'النتيجة'}</div><div class="muted" style="white-space:pre-wrap;">${j.report.ai_vision_ar}</div></div>`;
        }
        if (firstOut) {
          reviewHtml += `
            <div class="ba-grid">
              <div class="ba-box">
                <div class="kpi-label">قبل (النسخة الحالية)</div>
                <div class="meta-line">${beforeLabel}</div>
                ${beforeUrl ? `<img src="${beforeUrl}" alt="قبل" />` : `<div class="muted" style="padding:36px 0;">لا توجد صورة سابقة</div>`}
              </div>
              <div class="ba-box">
                <div class="kpi-label">بعد (النتيجة الجديدة)</div>
                <div class="meta-line">${firstOut.note || firstOut.filename}</div>
                ${(firstOut.is_image ? firstOut.url : firstOut.preview_url) ? `<img src="${firstOut.is_image ? firstOut.url : firstOut.preview_url}" alt="بعد" />` : `<div class="muted" style="padding:36px 0;">ملف جاهز: ${firstOut.filename}</div>`}
              </div>
            </div>
            <div class="btn-row" style="margin-top:16px;justify-content:flex-start;">
              ${canApprove ? `<button class="btn primary" onclick="approveJob('${j.id}')">✓ اعتماد النتيجة واستبدال الملف وتحديث المكتبة</button>` : ''}
              ${canApprove ? `<button class="btn" onclick="discardJob('${j.id}')">تجاهل وتجربة طريقة أخرى</button>` : ''}
              <a class="btn sm" href="${firstOut.url}" download="${firstOut.filename}">تحميل نسخة اختيارية</a>
            </div>
          `;
        }
        document.getElementById('modal-review').innerHTML = reviewHtml;
      }
    } catch (e) {}
  };
  tick();
  pollTimer = setInterval(tick, 1000);
}

async function approveJob(jid) {
  document.getElementById('modal-review').innerHTML = '<div class="muted">جاري اعتماد النتيجة وتحديث المكتبة والمعرض...</div>';
  const r = await fetch(`/api/jobs/${encodeURIComponent(jid)}/approve`, { method: 'POST' });
  const d = await r.json();
  notify(d.message || 'تم الاعتماد.');
  loadRepairInventory();
  if (d.ok && d.asset_id && d.next_actions && d.next_actions.length) {
    const aname = document.getElementById('modal-title').textContent.replace(/^تنفيذ عملية على:\s*/, '');
    document.getElementById('modal-review').innerHTML = `
      <div class="card" style="background:var(--bg);margin-top:12px;">
        <div class="card-title">✓ ${d.message}</div>
        <div class="muted" style="margin-bottom:10px;">يمكنك استكمال العملية التالية مباشرة على نفس الأصل الآن:</div>
        <div class="btn-row">
          ${d.next_actions.map((a, i) => `<button class="btn ${i===0?'primary':''}" onclick="openRepairActionModal('${d.asset_id}','${a.id}','${aname.replace(/'/g,"\\'")}','')">${a.label}</button>`).join('')}
          <button class="btn" onclick="closeModal()">إغلاق</button>
        </div>
      </div>
    `;
  } else {
    closeModal();
  }
}

async function discardJob(jid) {
  const r = await fetch(`/api/jobs/${encodeURIComponent(jid)}/discard`, { method: 'POST' });
  const d = await r.json();
  notify(d.message || 'تم التجاهل.');
  closeModal();
}

async function loadRepairInventory() {
  const q = document.getElementById('rep-q').value || '';
  const source = document.getElementById('rep-source').value || 'all_issues';
  const r = await fetch('/api/repair/inventory?' + new URLSearchParams({ q, source, limit: '35' }));
  const d = await r.json();
  if (d.counts) {
    document.getElementById('cnt-flagged').textContent = d.counts.flagged;
    document.getElementById('cnt-pbr').textContent = d.counts.needs_pbr;
    document.getElementById('cnt-rig').textContent = d.counts.needs_rig;
    document.getElementById('cnt-clean').textContent = d.counts.needs_cleanup;
  }
  document.getElementById('repair-list').innerHTML = (d.items || []).map(it => `
    <div class="repair-card">
      ${it.preview_url ? `<img class="repair-thumb" src="${it.preview_url}" loading="lazy" alt="${it.name}" />` : `<div class="repair-thumb" style="display:flex;align-items:center;justify-content:center;color:var(--dim);font-size:11px;">بلا معاينة</div>`}
      <div class="repair-body">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
          <div class="card-title" style="margin:0;direction:ltr;text-align:left;">${it.name}</div>
          <span class="meta-line" style="margin:0;">${it.track} · ${it.size_mb} MB</span>
        </div>
        <div class="btn-row">${(it.needs || []).map(n => `<span class="tag">${n}</span>`).join('')}</div>
        <div class="btn-row" style="margin-top:4px;">
          ${(it.actions || []).map((a, idx) => `<button class="btn ${idx===0?'primary':''} sm" onclick="openRepairActionModal('${it.asset_id}','${a.id}','${it.name.replace(/'/g,"\\'")}','${(it.preview_url||'').replace(/'/g,"\\'")}')">${a.label}</button>`).join('')}
        </div>
      </div>
    </div>
  `).join('') || '<div class="muted">لا توجد عناصر مطابقة.</div>';
}

async function openRepairActionModal(assetId, actionId, assetName, prevUrl) {
  if (actionId === 'smart_inspect') {
    openModal(`الفحص الذكي للمجلد: ${assetName}`, 'تحليل فعلي لمحتويات المجلد على القرص لتحديد السبب الحقيقي وأولوية الملفات الأصلية');
    document.getElementById('modal-steps').innerHTML = '<div class="muted">جاري دخول المجلد وفحص الصيغ والخامات والصور...</div>';
    const linkContext = window.STUDIO_LINK_CONTEXT || {};
    const inspectParams = new URLSearchParams({ asset_id: assetId, source_page: linkContext.source_page || 'command_center' });
    if (linkContext.correlation_id) inspectParams.set('correlation_id', linkContext.correlation_id);
    const r = await fetch('/api/repair/inspect?' + inspectParams.toString());
    const d = await r.json();
    document.getElementById('modal-steps').innerHTML = `
      <div class="card" style="background:var(--bg);margin-bottom:12px;">
        <div class="card-title">نتائج الفحص الفعلي للمجلد</div>
        <div class="meta-line" style="direction:ltr;text-align:left;margin-bottom:8px;">${d.folder}</div>
        ${(d.diagnoses || []).map(x => `<div class="step-item done"><span>• ${x}</span></div>`).join('')}
      </div>
      <div class="btn-row">
        ${(d.recommended_actions || []).map((a, i) => `<button class="btn ${i===0?'primary':''}" onclick="openRepairActionModal('${assetId}','${a.id}','${assetName.replace(/'/g,"\\'")}','${prevUrl.replace(/'/g,"\\'")}')">${a.label}</button>`).join('')}
      </div>
    `;
    return;
  }

  if (actionId === 'gen_then_paint') {
    actionId = 'pbr_paint';
  }
  if (actionId === 'open_blender') {
    openModal(`فتح في Blender 5.3: ${assetName}`, 'تذكير قبل التشغيل');
    document.getElementById('modal-reminder').style.display = 'block';
    document.getElementById('modal-reminder').textContent = 'سيتم فتح واجهة برنامج Blender 5.3. إذا كان Unity مفتوحاً يُنصح بإغلاقه لتوفير الذاكرة.';
    document.getElementById('modal-config').innerHTML = `<button class="btn primary" onclick="svcAction('start','blender'); closeModal();">فتح Blender 5.3 الآن</button>`;
    return;
  }

  // Show Pre-flight Reminder + Model Selector + Stats before starting!
  const catMap = { pbr_paint: 'pbr_paint', mesh_cleanup: 'mesh_cleanup', mesh_optimize: 'mesh_cleanup', auto_rigify: 'rigging', qa_fix: 'qa_fix' };
  const cat = catMap[actionId];
  openModal(`تنفيذ عملية على: ${assetName}`, 'اختر الإعداد ثم ابدأ التنفيذ — لن يتم تعديل الملف الأصلي إلا بعد موافقتك في شاشة (قبل / بعد).');

  if (actionId === 'pbr_paint') {
    const rem = document.getElementById('modal-reminder');
    rem.style.display = 'block';
    rem.textContent = 'تنبيه موارد: إكساء Hunyuan3D-2.1 يستهلك ذاكرة عالية على كرت RTX 5060 8GB. تأكد من إغلاق Unity والبرامج الثقيلة قبل الضغط على «بدء التنفيذ».';
  }

  const models = cat ? (MODEL_CATALOG[cat] || []) : [];
  document.getElementById('modal-config').innerHTML = `
    ${models.length ? `
      <div class="field">
        <label>اختر النموذج / المحرك المنفّذ</label>
        <select id="modal-model-sel" onchange="renderModelStats('${cat}', this.value, 'modal-model-stats')">
          ${models.map(m => `<option value="${escapeHtml(m.id)}">${escapeHtml(m.name_ar)}</option>`).join('')}
        </select>
        <div id="modal-model-stats" class="stats-strip"></div>
      </div>
    ` : ''}
    ${actionId === 'pbr_paint' ? `
      <div class="field">
        <label>وصف الخامات والألوان المطلوبة للإكساء (يولّد مرجعاً واقعياً بـ SDXL Turbo أولاً ثم يكسو به المجسم — بدلاً من استخدام الصورة المسطّحة القديمة)</label>
        <input id="modal-pbr-style" type="text" value="realistic weathered dark steel and wood ${assetName}, detailed PBR game asset, studio lighting" />
      </div>
      <label class="field" style="display:flex;gap:10px;align-items:flex-start;">
        <input id="modal-pbr-lowvram-confirm" type="checkbox" style="width:auto;margin-top:3px;" />
        <span>أوافق على أول اختبار إكساء منخفض الذاكرة على RTX 5060 8GB. قد يفشل بسبب حدود الذاكرة؛ سيبقى الأصل محفوظاً ولن يُستبدل تلقائياً.</span>
      </label>
    ` : ''}
    <div class="btn-row" style="margin-bottom:14px;">
      <button class="btn primary" onclick="executeRepairFromModal('${assetId}','${actionId}','${prevUrl.replace(/'/g,"\\'")}')">بدء التنفيذ الآن</button>
    </div>
  `;
  if (models.length) renderModelStats(cat, models[0].id, 'modal-model-stats');
}

async function executeRepairFromModal(assetId, actionId, prevUrl) {
  const chosenModel = document.getElementById('modal-model-sel')?.value || '';
  const stylePrompt = document.getElementById('modal-pbr-style')?.value?.trim() || '';
  const confirmLowVram = document.getElementById('modal-pbr-lowvram-confirm')?.checked || false;
  document.getElementById('modal-config').innerHTML = '';
  const map = {
    qa_fix: ['/api/jobs/qa-audit-fix', { asset_id: assetId, max_fix: 1, model_id: chosenModel }],
    pbr_paint: ['/api/jobs/pbr-paint', { asset_id: assetId, model_id: chosenModel || 'hy3d_fast', style_prompt: stylePrompt, confirm_low_vram: confirmLowVram }],
    material_prep: ['/api/jobs/material-prep', { asset_id: assetId }],
    mesh_cleanup: ['/api/jobs/mesh-cleanup', { asset_id: assetId, model_id: chosenModel }],
    mesh_optimize: ['/api/jobs/mesh-optimize', { asset_id: assetId, generate_lods: true, compress_glb: true, model_id: chosenModel }],
    auto_rigify: ['/api/jobs/auto-rigify', { asset_id: assetId, model_id: chosenModel }],
    export_unity: ['/api/export-unity', { asset_id: assetId }],
  };
  const entry = map[actionId];
  if (!entry) return;
  const r = await fetch(entry[0], { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(withJobContext(entry[1], actionId)) });
  const j = await r.json();
  if (j.id) trackJobInModal(j.id, prevUrl);
}

async function launchImageGenModal() {
  const prompt = document.getElementById('img-prompt').value.trim();
  const mid = document.getElementById('gen-img-model').value;
  const m = (MODEL_CATALOG.image_gen || []).find(x => x.id === mid) || { params: { width: 512, height: 512, steps: 4 } };
  openModal('توليد صورة محلياً (SDXL Turbo)', m.name_ar || '');
  const r = await fetch('/api/jobs/image-gen', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ prompt, ...(m.params || {}) })
  });
  const j = await r.json();
  if (j.id) trackJobInModal(j.id);
}

async function launchLlmModal() {
  const prompt = document.getElementById('localai-prompt').value.trim();
  const mid = document.getElementById('gen-llm-model').value;
  if (!mid) {
    notify('لا توجد نماذج متاحة للاختيار. شغّل LocalAI أو Ollama ثم حدّث القائمة.');
    return;
  }
  openModal(`تشغيل الذكاء اللغوي (${escapeHtml(mid)})`, 'سيتم استخدام النموذج المحدد دون تحويل صامت إلى مزود آخر');
  const r = await fetch('/api/jobs/localai-asset', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ prompt, model_id: mid })
  });
  const j = await r.json();
  if (j.id) trackJobInModal(j.id);
}

async function launchManualPbrModal() {
  const imgFile = document.getElementById('pbr-img').files[0];
  const meshFile = document.getElementById('pbr-mesh').files[0];
  const mid = document.getElementById('gen-pbr-model').value || 'hy3d_fast';
  if (!imgFile || !meshFile) { notify('ارفع الصورة المرجعية وملف المجسم معاً.'); return; }
  openModal(`إكساء وتلوين PBR (${mid})`, 'جاري رفع الملفات والتنفيذ داخل ComfyUI');
  const r = await fetch('/api/jobs/pbr-paint', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      image_b64: await fileToBase64(imgFile), image_name: imgFile.name,
      mesh_b64: await fileToBase64(meshFile), mesh_name: meshFile.name,
      model_id: mid
    })
  });
  const j = await r.json();
  if (j.id) trackJobInModal(j.id);
}

function updateCompareSlider(inp) {
  const box = inp.parentElement;
  const pct = inp.value;
  const afterImg = box.querySelector('.img-after');
  const line = box.querySelector('.tpl-compare-line');
  if (afterImg) afterImg.style.clipPath = `inset(0 0 0 ${pct}%)`;
  if (line) line.style.left = `${pct}%`;
}

async function loadTemplates() {
  window._tplLoaded = true;
  const q = document.getElementById('tpl-q').value || '';
  const cat = document.getElementById('tpl-cat').value || 'all';
  const access = document.getElementById('tpl-access').value || 'all';
  const r = await fetch('/api/templates/comfy?' + new URLSearchParams({ q, category: cat, access, limit: '300' }));
  const d = await r.json();

  document.getElementById('tpl-summary').textContent =
    `عرض ${d.shown} من ${d.total_free} قالباً مجانياً (${d.with_thumbs} بصور/صوتيات أصلية كاملة، منها ${d.interactive_pairs} تفاعلية قبل/بعد — تمت إزالة ${d.removed_paid_api} قالباً مدفوعاً).`;

  const catSel = document.getElementById('tpl-cat');
  if (catSel.options.length <= 1 && d.categories) {
    d.categories.forEach(c => { const o = document.createElement('option'); o.value = c; o.textContent = c; catSel.appendChild(o); });
  }

  document.getElementById('tpl-grid').innerHTML = (d.templates || []).map(t => {
    let mediaHtml = '';
    if (t.media_subtype === 'mp3' && t.thumb_url) {
      mediaHtml = `<div class="tpl-audio-box"><span class="tag">معاينة صوتية</span><audio controls preload="none" src="${t.thumb_url}" style="width:100%;"></audio></div>`;
    } else if (t.thumb_url && t.thumb_url_2 && t.thumbnail_variant === 'compareSlider') {
      mediaHtml = `<div class="tpl-media compare-box" title="اسحب للمقارنة بين قبل وبعد">
        <img src="${t.thumb_url}" loading="lazy" alt="${t.name}" />
        <img class="img-after" src="${t.thumb_url_2}" loading="lazy" alt="${t.name}" />
        <div class="tpl-compare-line"></div>
        <input class="tpl-compare-range" type="range" min="0" max="100" value="50" oninput="updateCompareSlider(this)" />
      </div>`;
    } else if (t.thumb_url && t.thumb_url_2) {
      mediaHtml = `<div class="tpl-media hover-dissolve" title="مرّر المؤشر للمعاينة التفاعلية">
        <img src="${t.thumb_url}" loading="lazy" alt="${t.name}" />
        <img class="img-after" src="${t.thumb_url_2}" loading="lazy" alt="${t.name}" />
      </div>`;
    } else if (t.thumb_url) {
      mediaHtml = `<div class="tpl-media"><img src="${t.thumb_url}" loading="lazy" alt="${t.name}" /></div>`;
    } else {
      mediaHtml = `<div class="tpl-media" style="display:flex;align-items:center;justify-content:center;color:var(--dim);font-size:12px;">${t.category}</div>`;
    }
    return `<div class="tpl-card">
      ${mediaHtml}
      <div class="tpl-body">
        <div class="card-title" style="font-size:13.5px;">${t.name}</div>
        <span class="tag">${t.access_label_ar}</span>
        <div class="muted" style="font-size:11.5px;flex:1;">${t.description || ''}</div>
        <button class="btn primary sm" onclick="openTemplateRunModal('${t.id.replace(/'/g,"\\'")}','${t.name.replace(/'/g,"\\'")}')">تشغيل القالب هنا (باختيار النموذج)</button>
      </div>
    </div>`;
  }).join('') || '<div class="muted">لا توجد قوالب مطابقة.</div>';
}

function openTemplateRunModal(tid, tname) {
  openModal(`تشغيل القالب: ${tname}`, 'اختر النموذج المنفّذ واطّلع على الدقة والوقت المطلوب ثم ابدأ التنفيذ مباشرة داخل اللوحة.');
  const models = MODEL_CATALOG.image_gen || [];
  document.getElementById('modal-config').innerHTML = `
    <div class="field">
      <label>اختر النموذج المنفّذ</label>
      <select id="tpl-modal-model" onchange="renderModelStats('image_gen', this.value, 'tpl-modal-stats')">
        ${models.map(m => `<option value="${m.id}">${m.name_ar}</option>`).join('')}
      </select>
      <div id="tpl-modal-stats" class="stats-strip"></div>
    </div>
    <div class="field"><label>الوصف النصي للتوليد (Prompt)</label><input id="tpl-modal-prompt" type="text" value="${tname}" /></div>
    <button class="btn primary" onclick="runTemplateFromModal()">تنفيذ الآن</button>
  `;
  if (models.length) renderModelStats('image_gen', models[0].id, 'tpl-modal-stats');
}

async function runTemplateFromModal() {
  const prompt = document.getElementById('tpl-modal-prompt').value.trim();
  const mid = document.getElementById('tpl-modal-model').value;
  const m = (MODEL_CATALOG.image_gen || []).find(x => x.id === mid) || { params: { width: 512, height: 512, steps: 4 } };
  document.getElementById('modal-config').innerHTML = '';
  const r = await fetch('/api/jobs/image-gen', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ prompt, ...(m.params || {}) })
  });
  const j = await r.json();
  if (j.id) trackJobInModal(j.id);
}

async function refreshAll() {
  try {
    const [r, lr, gr] = await Promise.all([
      fetch('/api/studio/services-live'),
      fetch('/api/localai/status'),
      fetch('/api/gateway/live')
    ]);
    const d = await r.json();
    const lai = await lr.json();
    const gw = await gr.json();

    const svcs = d.services || [];
    document.getElementById('kpi-svcs').textContent = `${svcs.filter(s => s.running).length} من ${svcs.length}`;
    document.getElementById('kpi-assets').textContent = d.assets_total || '3131';

    const gpu = d.gpu || {};
    const vFree = gpu.vram_free_mb || 0, vTot = gpu.vram_total_mb || 8151;
    document.getElementById('kpi-vram').textContent = `${(vFree / 1024).toFixed(1)} GB`;
    document.getElementById('bar-vram').style.width = Math.round(((vTot - vFree) / Math.max(1, vTot)) * 100) + '%';

    const ram = d.ram || {};
    const rFree = ram.ram_free_mb || 0, rTot = ram.ram_total_mb || 32768;
    document.getElementById('kpi-ram').textContent = `${(rFree / 1024).toFixed(1)} GB`;
    document.getElementById('bar-ram').style.width = Math.round(((rTot - rFree) / Math.max(1, rTot)) * 100) + '%';

    document.getElementById('services-list').innerHTML = svcs.map(s => `
      <div class="svc-row">
        <div><div class="svc-name">${s.name_ar}</div><div class="svc-desc">${s.desc_ar}</div></div>
        <div class="btn-row">
          <span class="svc-state">${s.running ? 'يعمل' : 'متوقف'}</span>
          ${!s.running ? `<button class="btn primary sm" onclick="svcAction('start', '${s.id}')">تشغيل</button>` : ''}
          ${s.running && s.stoppable ? `<button class="btn sm" onclick="svcAction('stop', '${s.id}')">إيقاف</button>` : ''}
          ${s.open_url ? `<a class="btn sm" href="${s.open_url}" target="_blank">فتح</a>` : ''}
        </div>
      </div>
    `).join('');

    document.getElementById('localai-status-line').textContent = lai.running
      ? `يعمل على 8080 · النماذج المحمّلة: ${(lai.models || []).join(', ') || 'لا يوجد'}`
      : 'متوقف — اضغط تشغيل LocalAI.';

    if (gw && gw.upstreams) {
      document.getElementById('gateway-providers').innerHTML = gw.upstreams.map(u => `
        <div class="svc-row">
          <div><div class="svc-name">${u.name}</div><div class="svc-desc">${u.kind === 'cloud' ? 'مزود سحابي' : 'مزود محلي'}</div></div>
          <span class="tag">${u.configured ? (u.available ? 'مفعّل ومتاح' : 'مضبوط') : 'غير مضبوط'}</span>
        </div>
      `).join('');
    }
  } catch (e) {}
}

loadModelCatalog();
const studioLinkParams = new URLSearchParams(location.search);
const linkedAssetId = studioLinkParams.get('asset_id') || '';
const linkedAssetName = studioLinkParams.get('asset_name') || linkedAssetId;
window.STUDIO_LINK_CONTEXT = linkedAssetId ? {
  asset_id: linkedAssetId,
  asset_name: linkedAssetName,
  source_page: 'asset_library',
  correlation_id: studioLinkParams.get('correlation_id') || ''
} : null;
if (location.hash === '#generate' || location.hash === '#generation') showTab('generate');
else if (location.hash === '#templates') showTab('templates');
else showTab('repair');
if (linkedAssetId) {
  showTab('repair');
  loadLinkedAsset3DViewer(linkedAssetId, linkedAssetName);
  setTimeout(() => openRepairActionModal(linkedAssetId, 'smart_inspect', linkedAssetName, ''), 180);
}
refreshAll();
setInterval(refreshAll, 15000);
</script>
</body>
</html>
"""
