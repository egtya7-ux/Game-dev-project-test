import fs from 'node:fs';
import path from 'node:path';
import { nomeSeguro } from './http';
import type { EstadoFonte } from './busca';
import type { Achado } from './tipos';

// Página única (HTML sem dependências) com os achados de uma busca. Abre no navegador ou vira aba de um card do
// Rastro (rastro_card acao "aba"). Todo texto que vem dos sites é escapado.

function esc(s: unknown): string {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);
}

function urlSegura(u: string | undefined): string {
  return u && /^https:\/\//i.test(u) ? esc(u) : '';
}

const ROTULO_USO = { sim: 'uso comercial', nao: 'não comercial', ver: 'confira a licença' } as const;

function cartao(a: Achado): string {
  const custo = a.custo.creditos > 0 ? `${a.custo.creditos} ${esc(a.custo.unidade ?? 'créditos')}` : 'grátis';
  const detalhes = [
    a.autor && `por ${esc(a.autor)}`,
    a.triangulos && `${a.triangulos.toLocaleString('pt-BR')} triângulos`,
    a.animado && 'animado',
    a.formatos?.length && esc(a.formatos.slice(0, 4).join(', ')),
  ].filter(Boolean);
  const mini = urlSegura(a.miniatura);
  return `<article class="card" data-fonte="${esc(a.fonte)}" data-uso="${a.licenca.comercial}" data-pago="${a.custo.creditos > 0 ? 1 : 0}">
  <div class="thumb">${mini ? `<img src="${mini}" alt="" loading="lazy" referrerpolicy="no-referrer">` : '<span>sem imagem</span>'}</div>
  <div class="corpo">
    <h3 title="${esc(a.nome)}">${esc(a.nome)}</h3>
    <div class="chips"><span class="chip fonte">${esc(a.fonte)}</span><span class="chip uso-${a.licenca.comercial}" title="${esc(a.licenca.aviso ?? '')}">${esc(a.licenca.codigo)} · ${ROTULO_USO[a.licenca.comercial]}</span><span class="chip ${a.custo.creditos > 0 ? 'pago' : 'gratis'}">${custo}</span></div>
    ${detalhes.length ? `<p class="det">${detalhes.join(' · ')}</p>` : ''}
    <div class="acoes">${urlSegura(a.pagina) ? `<a href="${urlSegura(a.pagina)}" target="_blank" rel="noopener">abrir no site</a>` : ''}<button type="button" data-ref="${esc(a.ref)}">copiar ref</button></div>
  </div>
</article>`;
}

export function htmlDaGaleria(consulta: string, quando: string, achados: Achado[], fontes: EstadoFonte[]): string {
  const nomesFontes = [...new Set(achados.map((a) => a.fonte))];
  const estados = fontes
    .map((f) => `<li class="${f.ok ? 'ok' : 'falha'}">${esc(f.fonte)}: ${f.ok ? `${f.achados} achados` : esc(f.pulada ?? f.erro ?? 'falhou')}</li>`)
    .join('');
  return `<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AssetHub · ${esc(consulta)}</title>
<style>
:root{--bg:#f7f6f2;--card:#fff;--txt:#1f1e1b;--sub:#6b6a64;--borda:#e2e0d8;--ok:#2f6b1f;--okbg:#e8f3dc;--nao:#8f2a2a;--naobg:#fbe9e9;--ver:#7a4a06;--verbg:#fbefd9;--pago:#5a3d9c;--pagobg:#eeeafc;--fonte:#2c4a6b;--fontebg:#e5eef8}
@media (prefers-color-scheme:dark){:root{--bg:#1b1a18;--card:#262522;--txt:#ecebe6;--sub:#a3a199;--borda:#3a3934;--ok:#b9e08f;--okbg:#25381a;--nao:#f3b3b3;--naobg:#452020;--ver:#f5cf8a;--verbg:#43300f;--pago:#cfc3f6;--pagobg:#322a4f;--fonte:#b8d3f0;--fontebg:#1f3047}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;padding:24px 16px}
header{max-width:1200px;margin:0 auto 16px}h1{font-size:22px;font-weight:600;margin:0 0 4px}.sub{color:var(--sub);margin:0 0 12px}
ul.fontes{list-style:none;padding:0;margin:0 0 12px;display:flex;flex-wrap:wrap;gap:6px}ul.fontes li{font-size:13px;padding:2px 10px;border-radius:999px;border:1px solid var(--borda)}ul.fontes li.falha{color:var(--nao)}
.filtros{display:flex;flex-wrap:wrap;gap:8px;align-items:center;font-size:14px}.filtros select,.filtros label{font:inherit;color:inherit;background:var(--card);border:1px solid var(--borda);border-radius:8px;padding:4px 8px}
main{max-width:1200px;margin:0 auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--borda);border-radius:12px;overflow:hidden;display:flex;flex-direction:column}
.thumb{aspect-ratio:1/1;background:var(--borda);display:flex;align-items:center;justify-content:center;color:var(--sub);font-size:13px}.thumb img{width:100%;height:100%;object-fit:cover;display:block}
.corpo{padding:10px 12px 12px;display:flex;flex-direction:column;gap:6px;flex:1}h3{font-size:15px;font-weight:600;margin:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.chips{display:flex;flex-wrap:wrap;gap:4px}.chip{font-size:12px;padding:1px 8px;border-radius:999px}.fonte{color:var(--fonte);background:var(--fontebg)}.uso-sim,.gratis{color:var(--ok);background:var(--okbg)}.uso-nao{color:var(--nao);background:var(--naobg)}.uso-ver{color:var(--ver);background:var(--verbg)}.pago{color:var(--pago);background:var(--pagobg)}
.det{margin:0;color:var(--sub);font-size:13px}.acoes{margin-top:auto;display:flex;gap:10px;align-items:center;font-size:13px}.acoes a{color:var(--fonte)}.acoes button{font:inherit;font-size:12px;color:var(--sub);background:none;border:1px solid var(--borda);border-radius:6px;padding:1px 8px;cursor:pointer}
.vazio{grid-column:1/-1;color:var(--sub);text-align:center;padding:40px 0}
</style>
</head>
<body>
<header>
<h1>${esc(consulta)}</h1>
<p class="sub">${achados.length} achados · ${esc(new Date(quando).toLocaleString('pt-BR'))} · AssetHub</p>
<ul class="fontes">${estados}</ul>
<div class="filtros">
<select id="f-fonte"><option value="">todos os sites</option>${nomesFontes.map((f) => `<option>${esc(f)}</option>`).join('')}</select>
<select id="f-uso"><option value="">qualquer licença</option><option value="sim">só uso comercial</option><option value="ver">confira a licença</option><option value="nao">não comercial</option></select>
<label><input type="checkbox" id="f-gratis"> só grátis</label>
</div>
</header>
<main id="grade">${achados.map(cartao).join('\n') || '<p class="vazio">Nenhum achado.</p>'}</main>
<script>
const g=document.getElementById('grade');const ff=document.getElementById('f-fonte'),fu=document.getElementById('f-uso'),fg=document.getElementById('f-gratis');
function filtrar(){for(const c of g.querySelectorAll('.card')){const ok=(!ff.value||c.dataset.fonte===ff.value)&&(!fu.value||c.dataset.uso===fu.value)&&(!fg.checked||c.dataset.pago==='0');c.style.display=ok?'':'none';}}
[ff,fu,fg].forEach(e=>e.addEventListener('change',filtrar));
g.addEventListener('click',e=>{const b=e.target.closest('button[data-ref]');if(!b)return;try{navigator.clipboard.writeText(b.dataset.ref);b.textContent='copiado';setTimeout(()=>b.textContent='copiar ref',1200);}catch(_){}});
</script>
</body>
</html>`;
}

export function gravarGaleria(pasta: string, consulta: string, quando: string, achados: Achado[], fontes: EstadoFonte[]): string {
  fs.mkdirSync(pasta, { recursive: true });
  // Carimbo na hora local do PC (o ISO de "quando" é UTC).
  const d = new Date(quando);
  const local = new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString();
  const carimbo = local.slice(0, 16).replace(/[-:T]/g, '').replace(/^(\d{8})(\d{4})$/, '$1-$2');
  const arquivo = path.join(pasta, `${carimbo}_${nomeSeguro(consulta, 'busca').replace(/\s+/g, '-').toLowerCase()}.html`);
  fs.writeFileSync(arquivo, htmlDaGaleria(consulta, quando, achados, fontes), 'utf8');
  return arquivo;
}
