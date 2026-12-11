// Teste de ponta a ponta pelo MCP, do jeito que o Claude usa: cada site, cada ferramenta, os erros e duas conversas
// ao mesmo tempo. Não gasta nada: o download pago só é testado até a trava.
// Uso: node scripts/testar-tudo.mjs   (sai com código 1 se algum item falhar)
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const raiz = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'assethub-teste-'));

async function abrir() {
  const c = new Client({ name: 'testar-tudo', version: '0.0.1' });
  await c.connect(new StdioClientTransport({ command: process.execPath, args: [path.join(raiz, 'dist', 'index.js')] }));
  return c;
}
const cli = await abrir();
async function chamar(name, args, c = cli) {
  const r = await c.callTool({ name, arguments: args }, undefined, { timeout: 120_000 });
  return { erro: Boolean(r.isError), dados: JSON.parse(r.content[0].text) };
}

const resultados = [];
async function item(nome, fn) {
  const inicio = Date.now();
  try {
    const detalhe = await fn();
    resultados.push({ nome, ok: true, detalhe, ms: Date.now() - inicio });
  } catch (e) {
    resultados.push({ nome, ok: false, detalhe: String(e?.message ?? e), ms: Date.now() - inicio });
  }
}
function exigir(cond, msg) {
  if (!cond) throw new Error(msg);
}

/** Confere que os arquivos existem, têm tamanho e que glb/gltf/zip/hdr são o que dizem ser. */
function conferirArquivos(arquivos) {
  exigir(arquivos?.length, 'nenhum arquivo');
  let total = 0;
  for (const f of arquivos) {
    exigir(fs.existsSync(f), `não existe: ${f}`);
    const tam = fs.statSync(f).size;
    exigir(tam > 0, `vazio: ${f}`);
    total += tam;
    const cab = fs.readFileSync(f).subarray(0, 16);
    const ext = path.extname(f).toLowerCase();
    const inicio = fs.readFileSync(f).subarray(0, 64).toString('latin1').toLowerCase();
    exigir(ext === '.html' || (!inicio.includes('<!doctype html') && !inicio.includes('<html')), `${path.basename(f)} é uma página de erro, não o arquivo`);
    if (ext === '.glb') exigir(cab.subarray(0, 4).toString() === 'glTF', `${path.basename(f)} não é GLB`);
    if (ext === '.zip') exigir(cab[0] === 0x50 && cab[1] === 0x4b, `${path.basename(f)} não é zip`);
    if (ext === '.gltf') exigir(JSON.parse(fs.readFileSync(f, 'utf8')).asset, `${path.basename(f)} não é glTF`);
    if (ext === '.hdr') exigir(cab.toString('latin1').startsWith('#?'), `${path.basename(f)} não é HDR`);
  }
  return `${arquivos.length} arquivo(s), ${(total / 1e6).toFixed(1)} MB`;
}

// ---------- ferramentas ----------
await item('7 ferramentas no MCP', async () => {
  const { tools } = await cli.listTools();
  exigir(tools.length === 7, `vieram ${tools.length}`);
  return tools.map((t) => t.name).join(', ');
});

let fontes = [];
await item('assethub_fontes', async () => {
  const { dados } = await chamar('assethub_fontes', {});
  fontes = dados;
  exigir(dados.length === 9, `vieram ${dados.length} fontes`);
  const tripo = dados.find((f) => f.fonte === 'tripo');
  exigir(Number.isFinite(tripo?.saldo?.creditos), 'saldo do Tripo não veio');
  return `9 fontes; saldo do Tripo ${tripo.saldo.creditos}, cota ${tripo.saldo.cota?.usada}/${tripo.saldo.cota?.total}`;
});

// ---------- cada site: busca e detalhe ----------
const CONSULTAS = { tripo: 'chest', sketchfab: 'chest', polyhaven: 'barrel', ambientcg: 'wood', polypizza: 'tree', kenney: 'castle', quaternius: 'monster', gso: 'mug', nasa: 'apollo' };
const primeiros = {};
for (const [fonte, consulta] of Object.entries(CONSULTAS)) {
  await item(`busca · ${fonte} ("${consulta}")`, async () => {
    const { dados } = await chamar('assethub_buscar', { consulta, fontes: [fonte], limite_por_fonte: 5, galeria: false });
    const est = dados.fontes.find((f) => f.fonte === fonte);
    exigir(est?.ok, `falhou: ${est?.erro ?? est?.pulada}`);
    exigir(dados.achados.length > 0, 'nenhum achado');
    const a = dados.achados[0];
    exigir(a.ref.startsWith(`${fonte}:`) && a.nome && a.licenca && a.custo, 'achado sem ref, nome, licença ou custo');
    primeiros[fonte] = dados.achados;
    const semFoto = dados.achados.filter((x) => !x.miniatura).length;
    return `${dados.achados.length} achados; 1º "${a.nome}" | ${a.licenca} | ${a.custo}${semFoto ? ` | ${semFoto} sem foto` : ''}`;
  });
  await item(`detalhe · ${fonte}`, async () => {
    const ref = primeiros[fonte]?.[0]?.ref;
    exigir(ref, 'sem achado para ver');
    const { erro, dados } = await chamar('assethub_ver', { ref });
    exigir(!erro, dados.erro);
    exigir(dados.achado?.ref === ref, 'o resumo guardado não voltou');
    return dados.do_site ? `${Object.keys(dados.do_site).length} campos do site` : 'só o resumo (o site não tem página de detalhe na API)';
  });
}

// ---------- downloads grátis ----------
async function baixarDe(fonte, consulta, tipo, extra = {}) {
  const { dados: b } = await chamar('assethub_buscar', { consulta, fontes: [fonte], tipo, limite_por_fonte: 5, galeria: false });
  exigir(b.achados.length, `nada achado em ${fonte} para "${consulta}"`);
  const ref = b.achados[0].ref;
  const pasta = path.join(tmp, fonte + '-' + (tipo ?? 'x'));
  const { erro, dados } = await chamar('assethub_baixar', { ref, pasta, ...extra });
  exigir(!erro && dados.baixado, `não baixou ${ref}: ${JSON.stringify(dados).slice(0, 200)}`);
  exigir(fs.existsSync(path.join(pasta, 'LICENCA.txt')), 'sem LICENCA.txt');
  return `${ref.slice(0, 48)} → ${conferirArquivos(dados.arquivos)}${dados.nota ? ` (${dados.nota})` : ''}`;
}
await item('download · Poly Haven modelo (glTF 1k + texturas)', () => baixarDe('polyhaven', 'barrel', 'modelo', { resolucao: '1k' }));
await item('download · Poly Haven HDRI (hdr 1k)', () => baixarDe('polyhaven', 'sunset', 'hdri', { resolucao: '1k' }));
await item('download · Poly Haven material (glTF 1k)', () => baixarDe('polyhaven', 'planks', 'material', { resolucao: '1k' }));
await item('download · ambientCG material (1K-JPG)', () => baixarDe('ambientcg', 'planks', 'material', { resolucao: '1K' }));
await item('download · ambientCG HDRI', () => baixarDe('ambientcg', 'sky', 'hdri', { resolucao: '1K' }));
// O ambientCG tem poucos modelos 3D (34 em 29/10/2026: frutas, tocos…); "rock" só tem material.
await item('download · ambientCG modelo 3D', () => baixarDe('ambientcg', 'stump', 'modelo', { resolucao: '1K' }));
await item('download · Poly Pizza sem chave (GLB)', () => baixarDe('polypizza', 'tree', 'modelo'));
await item('download · Kenney pacote', () => baixarDe('kenney', 'furniture', 'modelo'));
// Quaternius: o pacote do Drive vai para uma pasta fixa, para a próxima rodada continuar de onde parou se o Google
// limitar; o do itch.io é um zip só.
await item('download · Quaternius pelo Google Drive (Ultimate Monsters, glTF)', async () => {
  const pasta = path.join(raiz, 'dados', 'teste-quaternius-drive');
  // Como o agente faz: chama de novo enquanto a resposta for "parcial" (cada chamada trabalha no máximo 45 s).
  let erro, dados, chamadas = 0;
  const passos = [];
  do {
    if (chamadas) await new Promise((r) => setTimeout(r, 15_000));
    ({ erro, dados } = await chamar('assethub_baixar', { ref: 'quaternius:ultimatemonsters', pasta, formato: 'gltf' }));
    chamadas++;
    if (dados.parcial) passos.push(`${dados.vieram}/${dados.total}`);
  } while (!erro && dados.parcial && chamadas < 3);
  exigir(!erro && dados.baixado, `${dados.mensagem ?? JSON.stringify(dados).slice(0, 300)} (passos: ${passos.join(' → ')})`);
  if (passos.length) console.error(`   Drive em ${chamadas} chamadas: ${passos.join(' → ')} → completo`);
  exigir(dados.licenca?.codigo === 'CC0', `licença esperada CC0 (License.txt), veio ${dados.licenca?.codigo}`);
  return `${conferirArquivos(dados.arquivos)}; licença ${dados.licenca.codigo} (${dados.licenca.aviso})`;
});
await item('download · Quaternius pelo itch.io (Bestiary)', async () => {
  const pasta = path.join(tmp, 'quaternius-itch');
  const { erro, dados } = await chamar('assethub_baixar', { ref: 'quaternius:bestiarydungeonmonsterskit', pasta });
  exigir(!erro && dados.baixado, JSON.stringify(dados).slice(0, 300));
  return `${conferirArquivos(dados.arquivos)}; licença ${dados.licenca?.codigo}`;
});
await item('download · Gazebo Fuel', () => baixarDe('gso', 'mug', 'modelo'));
await item('download · NASA', () => baixarDe('nasa', 'apollo', 'modelo'));

// ---------- recusas, erros e a trava ----------
async function recusa(ref, padrao) {
  const { erro, dados } = await chamar('assethub_baixar', { ref, pasta: path.join(tmp, 'recusa') });
  const texto = JSON.stringify(dados);
  exigir(erro || dados.recusado || dados.precisaOk, `devia recusar: ${texto.slice(0, 160)}`);
  exigir(padrao.test(texto), `mensagem inesperada: ${texto.slice(0, 200)}`);
  return (dados.motivo ?? dados.erro ?? dados.mensagem ?? '').slice(0, 110);
}
await item('download · Sketchfab com o token (GLB)', async () => {
  const sk = fontes.find((f) => f.fonte === 'sketchfab');
  exigir(sk?.download, `download do Sketchfab desligado: ${sk?.motivo}`);
  return baixarDe('sketchfab', 'treasure chest', 'modelo', { formato: 'glb' });
});
await item('erro · ref sem fonte', () => recusa('semdoispontos', /ref inválida/));
await item('erro · fonte desconhecida', () => recusa('xyz:1', /não conheço/));
await item('trava · Tripo sem aceitar_custo não gasta', async () => {
  const ref = primeiros.tripo?.[0]?.ref;
  exigir(ref, 'sem achado do Tripo');
  const { dados: g0 } = await chamar('assethub_gastos', {});
  const { dados } = await chamar('assethub_baixar', { ref });
  exigir(dados.precisaOk && dados.custo.creditos === 5 && Number.isFinite(dados.saldo?.creditos), JSON.stringify(dados).slice(0, 200));
  const { dados: g } = await chamar('assethub_gastos', {});
  exigir(g.gasto_hoje === g0.gasto_hoje, `o gasto do dia mudou: ${g0.gasto_hoje} → ${g.gasto_hoje}`);
  return `custo ${dados.custo.creditos}, saldo ${dados.saldo.creditos}, gasto do dia igual (${g.gasto_hoje})`;
});

// ---------- filtros, memória, galeria ----------
await item('filtro · uso cc0 só devolve CC0', async () => {
  const { dados } = await chamar('assethub_buscar', { consulta: 'castle', uso: 'cc0', galeria: false, limite_total: 200 });
  const fora = dados.achados.filter((a) => !a.licenca.startsWith('CC0'));
  exigir(!fora.length, `veio fora de CC0: ${fora.map((a) => a.ref).join(', ')}`);
  return `${dados.total} achados CC0, ${dados.removidos_pela_licenca ?? 0} tirados`;
});
await item('filtro · uso comercial não traz NÃO comercial', async () => {
  const { dados } = await chamar('assethub_buscar', { consulta: 'dragon', uso: 'comercial', galeria: false, limite_total: 200 });
  const ruins = dados.achados.filter((a) => /NÃO comercial|confira/.test(a.licenca));
  exigir(!ruins.length, `veio: ${ruins.map((a) => a.ref + ' ' + a.licenca).join('; ')}`);
  return `${dados.total} achados, ${dados.removidos_pela_licenca ?? 0} tirados`;
});
await item('filtro · tipo hdri só traz HDRI', async () => {
  const { dados } = await chamar('assethub_buscar', { consulta: 'night', tipo: 'hdri', galeria: false, limite_total: 200 });
  const outros = dados.achados.filter((a) => a.tipo !== 'hdri');
  exigir(dados.total > 0 && !outros.length, `outros tipos: ${outros.map((a) => a.ref).join(', ')}`);
  return `${dados.total} HDRIs`;
});
await item('assethub_historico', async () => {
  const { dados } = await chamar('assethub_historico', { consulta: 'barrel', limite: 5 });
  exigir(dados.length > 0 && dados[0].vezes >= 1, 'não achou no histórico');
  return `${dados.length} guardados; 1º "${dados[0].nome}" visto ${dados[0].vezes}×`;
});
await item('assethub_galeria (refaz a última)', async () => {
  const { erro, dados } = await chamar('assethub_galeria', {});
  exigir(!erro && fs.existsSync(dados.galeria), `sem arquivo: ${JSON.stringify(dados)}`);
  const html = fs.readFileSync(dados.galeria, 'utf8');
  exigir(html.includes('<main id="grade">'), 'HTML sem a grade');
  return path.basename(dados.galeria);
});

// ---------- duas conversas ao mesmo tempo ----------
await item('duas conversas buscando ao mesmo tempo (banco sem trava)', async () => {
  const outro = await abrir();
  const rodadas = await Promise.all([
    chamar('assethub_buscar', { consulta: 'chair', galeria: false }, cli),
    chamar('assethub_buscar', { consulta: 'table', galeria: false }, outro),
    chamar('assethub_buscar', { consulta: 'lamp', galeria: false }, cli),
    chamar('assethub_buscar', { consulta: 'sofa', galeria: false }, outro),
  ]);
  await outro.close();
  const ruins = rodadas.filter((r) => r.erro);
  exigir(!ruins.length, ruins.map((r) => r.dados.erro).join(' | '));
  return rodadas.map((r) => `${r.dados.consulta}=${r.dados.total}`).join(' ');
});

await cli.close();

const falhas = resultados.filter((r) => !r.ok);
for (const r of resultados) console.log(`${r.ok ? 'OK   ' : 'FALHA'} ${r.nome.padEnd(52)} ${String(r.ms).padStart(6)} ms  ${r.detalhe}`);
console.log(`\n${resultados.length - falhas.length} de ${resultados.length} itens ok. Arquivos de teste em ${tmp}`);
process.exit(falhas.length ? 1 : 0);
