import fs from 'node:fs';
import path from 'node:path';
import { ErroPaginaNoLugar, nomeSeguro } from '../http';
import type { Achado, Conector, Contexto, Licenca } from '../tipos';
import { desescapar, emLotes, lembrar, temTodas } from './comum';

// Base: dcc-mcp/dcc-asset-quaternius @3b28750 (MIT), com o que mudou até 29/10/2026:
// - as tags agora são lidas (a expressão de lá nunca casava) e as palavras escondidas do <noscript> entram na busca;
// - a licença é por pacote. Os antigos são CC0 (o License.txt e a página do pacote dizem); desde 28/08/2026 a licença
//   geral do site é a Quaternius Asset License v1.0 (https://quaternius.com/license.html, lida em 28/10/2026), usada nos novos;
// - o download funciona: pacote antigo = pasta pública do Google Drive (lista em embeddedfolderview, arquivo em
//   drive.usercontent.google.com); pacote novo = itch.io grátis (download_url → página de downloads → file/<id>).

const SITE = 'https://quaternius.com';
const CARTAO = /<div class="pack">([\s\S]*?)<\/noscript>/g;
const NAVEGADOR = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36';

export const QAL: Licenca = {
  codigo: 'QAL-1.0',
  original: 'Quaternius Asset License v1.0',
  comercial: 'sim',
  credito: false,
  aviso: 'grátis em jogo comercial, sem crédito; não pode revender nem repassar os modelos como asset ou pacote',
  url: `${SITE}/license.html`,
};
const CC0_DO_PACOTE: Licenca = {
  codigo: 'CC0',
  comercial: 'sim',
  credito: false,
  aviso: 'a página e o License.txt do pacote dizem CC0 (pacote de antes da mudança para a QAL v1.0 em 28/08/2026)',
  url: 'https://creativecommons.org/publicdomain/zero/1.0/',
};

interface Pacote {
  slug: string;
  titulo: string;
  capa?: string;
  tags: string[];
  palavras: string;
}

export function lerHome(html: string): Pacote[] {
  const saida: Pacote[] = [];
  for (const m of html.matchAll(CARTAO)) {
    const bloco = m[1];
    const link = /<a href="\/packs\/([^"]+)\.html"/.exec(bloco);
    if (!link) continue;
    const titulo = /<div class="PackText">([\s\S]*?)<!--/.exec(bloco)?.[1];
    saida.push({
      slug: link[1],
      titulo: desescapar(titulo ?? link[1]),
      capa: /<img[^>]+src="([^"]+)"/.exec(bloco)?.[1],
      tags: [...bloco.matchAll(/<div class="(?:viewtag )?tags">([\s\S]*?)<\/div>/g)].map((t) => desescapar(t[1])),
      palavras: desescapar(/<noscript>([\s\S]*)$/.exec(bloco)?.[1] ?? ''),
    });
  }
  return saida;
}

export interface PaginaPacote {
  drive?: string;
  itch?: string;
  licenca: Licenca;
}

export function lerPaginaPacote(html: string): PaginaPacote {
  return {
    drive: /https:\/\/drive\.google\.com\/drive\/folders\/([A-Za-z0-9_-]+)/.exec(html)?.[1],
    itch: /https:\/\/quaternius\.itch\.io\/[a-z0-9-]+/.exec(html)?.[0],
    licenca: /creativecommons\.org\/publicdomain\/zero/.test(html) ? CC0_DO_PACOTE : QAL,
  };
}

let lista: (() => Promise<Pacote[]>) | undefined;
function pacotes(ctx: Contexto): Promise<Pacote[]> {
  lista ??= lembrar(12, async () => {
    const todos = lerHome(await ctx.http.texto(`${SITE}/`));
    if (!todos.length) throw new Error('a lista da Quaternius veio vazia (o site mudou ou não respondeu)');
    return todos;
  });
  return lista();
}

const paginas = new Map<string, Promise<PaginaPacote>>();
function paginaDoPacote(slug: string, ctx: Contexto): Promise<PaginaPacote> {
  if (!paginas.has(slug)) {
    paginas.set(
      slug,
      ctx.http.texto(`${SITE}/packs/${slug}.html`).then(lerPaginaPacote, (e) => {
        paginas.delete(slug);
        throw e;
      }),
    );
  }
  return paginas.get(slug)!;
}

function paraAchado(p: Pacote, pg?: PaginaPacote): Achado {
  return {
    ref: `quaternius:${p.slug}`,
    fonte: 'quaternius',
    id: p.slug,
    nome: p.titulo,
    tipo: 'pack',
    pagina: `${SITE}/packs/${p.slug}.html`,
    miniatura: p.capa ? new URL(p.capa, SITE).href : undefined,
    autor: 'Quaternius',
    licenca: pg?.licenca ?? QAL,
    custo: { creditos: 0 },
    formatos: ['gltf', 'fbx', 'obj', 'blend'],
    tags: p.tags,
    extra: { palavras: p.palavras.slice(0, 200), download: pg?.drive ? 'google drive' : pg?.itch ? 'itch.io' : undefined },
  };
}

// ---------- Google Drive (pasta pública) ----------

interface ItemDrive {
  id: string;
  nome: string;
  pasta: boolean;
}

export function lerPastaDrive(html: string): ItemDrive[] {
  return [...html.matchAll(/<a href="https:\/\/drive\.google\.com\/(file\/d|drive\/folders)\/([A-Za-z0-9_-]+)[^"]*"[^>]*>[\s\S]*?<div class="flip-entry-title">([^<]+)<\/div>/g)].map(
    (m) => ({ id: m[2], nome: desescapar(m[3]), pasta: m[1] === 'drive/folders' }),
  );
}

const PASTA_DE_FORMATO = /^(blends?|fbx|gltf|glb|obj|usdz?|stl)$/i;
const TEMPO_POR_CHAMADA = 40_000;

// A lista de cada pasta fica guardada por 1 hora: a chamada seguinte de um download em partes já começa baixando.
const listasDoDrive = new Map<string, { quando: number; arquivos: { id: string; rel: string }[] }>();

async function arquivosDoDrive(raiz: string, formato: string, ctx: Contexto): Promise<{ id: string; rel: string }[]> {
  const chave = `${raiz}|${formato}`;
  const guardada = listasDoDrive.get(chave);
  if (guardada && Date.now() - guardada.quando < 3_600_000) return guardada.arquivos;
  const arquivos = await listarDrive(raiz, formato, ctx);
  listasDoDrive.set(chave, { quando: Date.now(), arquivos });
  return arquivos;
}

/** Lista os arquivos a baixar: entra em todas as subpastas, mas das pastas de formato (FBX, glTF, OBJ, Blends) só na escolhida. */
async function listarDrive(raiz: string, formato: string, ctx: Contexto): Promise<{ id: string; rel: string }[]> {
  const quero = /fbx/i.test(formato) ? /fbx/i : /obj/i.test(formato) ? /obj/i : /blend/i.test(formato) ? /blend/i : /gl(tf|b)/i;
  const saida: { id: string; rel: string }[] = [];
  async function andar(id: string, rel: string, nivel: number): Promise<void> {
    if (nivel > 4 || saida.length > 600) return;
    const itens = lerPastaDrive(await ctx.http.texto(`https://drive.google.com/embeddedfolderview?id=${id}`, { cabecalhos: { 'User-Agent': NAVEGADOR } }));
    const formatos = itens.filter((i) => i.pasta && PASTA_DE_FORMATO.test(i.nome));
    const escolhida = formatos.find((i) => quero.test(i.nome)) ?? formatos.find((i) => /fbx/i.test(i.nome)) ?? formatos[0];
    for (const i of itens) {
      const caminho = rel ? `${rel}/${nomeSeguro(i.nome)}` : nomeSeguro(i.nome);
      if (!i.pasta) saida.push({ id: i.id, rel: caminho });
      else if (!PASTA_DE_FORMATO.test(i.nome) || i === escolhida) await andar(i.id, caminho, nivel + 1);
    }
  }
  await andar(raiz, '', 0);
  return saida;
}

/** Arquivo já baixado e bom (não vazio, não é página de erro): pula na próxima tentativa. */
function jaTem(destino: string): boolean {
  try {
    if (fs.statSync(destino).size === 0) return false;
    const inicio = fs.readFileSync(destino).subarray(0, 64).toString('latin1').toLowerCase();
    return !inicio.includes('<!doctype html') && !inicio.includes('<html');
  } catch {
    return false;
  }
}

/**
 * O Drive limita a velocidade: o mesmo arquivo ora vem, ora vem a página "Quota exceeded" (medido em 29/10/2026).
 * Baixa um por vez, alterna os dois endereços e espera mais a cada recusa.
 */
async function baixarDoDrive(id: string, destino: string, ctx: Contexto, ate: number): Promise<boolean> {
  if (jaTem(destino)) return true;
  const enderecos = [
    `https://drive.usercontent.google.com/download?id=${id}&export=download&confirm=t`,
    `https://drive.google.com/uc?export=download&id=${id}&confirm=t`,
  ];
  const esperas = [0, 2000, 5000, 10000];
  for (let i = 0; i < esperas.length; i++) {
    if (Date.now() + esperas[i] > ate) return false;
    if (esperas[i]) await new Promise((r) => setTimeout(r, esperas[i]));
    try {
      await ctx.http.arquivo(enderecos[i % 2], destino, { tempo: 60_000, cabecalhos: { 'User-Agent': NAVEGADOR } });
      if (jaTem(destino)) return true;
    } catch (e: any) {
      // Página "Quota exceeded", queda de rede ("fetch failed") ou demora: tenta de novo; outro erro sobe.
      const deRede = e instanceof TypeError || /fetch failed|aborted|timeout|ECONNRESET|ETIMEDOUT/i.test(String(e?.message ?? e));
      if (!(e instanceof ErroPaginaNoLugar) && !deRede) throw e;
    }
  }
  return false;
}

function licencaDoTexto(texto: string): Licenca | undefined {
  if (/CC0|publicdomain\/zero|Public Domain/i.test(texto)) return { ...CC0_DO_PACOTE, aviso: 'o License.txt do pacote diz CC0' };
  if (/Quaternius Asset License/i.test(texto)) return QAL;
  return undefined;
}

// ---------- itch.io (download grátis) ----------

/** Sessão com cookie, porque o itch.io amarra o csrf_token ao cookie itchio_token. */
function sessaoItch(ctx: Contexto) {
  if (!ctx.http.bruto) throw new Error('este Http não faz pedidos crus (precisa de bruto)');
  const bruto = ctx.http.bruto.bind(ctx.http);
  const pote = new Map<string, string>();
  return async (url: string, corpo?: string, referer?: string): Promise<Response> => {
    const cab: Record<string, string> = { 'User-Agent': NAVEGADOR, Cookie: [...pote].map(([k, v]) => `${k}=${v}`).join('; ') };
    if (corpo !== undefined) Object.assign(cab, { 'Content-Type': 'application/x-www-form-urlencoded', 'X-Requested-With': 'XMLHttpRequest' });
    if (referer) cab.Referer = referer;
    let r = await bruto(url, { corpo, cabecalhos: cab });
    // 429 = muitos pedidos seguidos: espera e tenta mais duas vezes antes de desistir.
    for (const espera of [15_000, 45_000]) {
      if (r.status !== 429) break;
      await new Promise((ok) => setTimeout(ok, espera));
      r = await bruto(url, { corpo, cabecalhos: cab });
    }
    if (r.status === 429) throw new Error('o itch.io pediu para esperar (429, muitos pedidos seguidos); tente de novo em alguns minutos');
    for (const c of r.headers.getSetCookie?.() ?? []) {
      const [kv] = c.split(';');
      const i = kv.indexOf('=');
      if (i > 0) pote.set(kv.slice(0, i), kv.slice(i + 1));
    }
    return r;
  };
}

/** O itch.io troca a ordem dos atributos a cada página (class antes ou depois de title): lê o nome pelo texto do <strong>. */
export function lerUploadsItch(html: string): { id: string; nome: string; tamanho?: string }[] {
  const saida: { id: string; nome: string; tamanho?: string }[] = [];
  for (const m of html.matchAll(/data-upload_id="(\d+)"/g)) {
    const trecho = html.slice(m.index!, m.index! + 1200);
    const nome = /<strong\b[^>]*\bclass="name"[^>]*>([^<]+)<\/strong>/.exec(trecho)?.[1];
    if (!nome || saida.some((u) => u.id === m[1])) continue;
    saida.push({ id: m[1], nome: desescapar(nome), tamanho: /class="file_size"[^>]*><span>([^<]+)</.exec(trecho)?.[1] });
  }
  return saida;
}

async function baixarDoItch(jogo: string, formato: string, pasta: string, ctx: Contexto): Promise<{ arquivo: string; nome: string }> {
  const pedir = sessaoItch(ctx);
  const pagina = await (await pedir(jogo)).text();
  const csrf = /name="csrf_token" value="([^"]+)"/.exec(pagina)?.[1];
  if (!csrf) throw new Error('o itch.io não devolveu o csrf_token');
  const link = (await (await pedir(`${jogo}/download_url`, `csrf_token=${encodeURIComponent(csrf)}`, jogo)).json()) as { url?: string };
  if (!link?.url) throw new Error(`o itch.io não deu o link de download (o pacote pode ser pago): ${JSON.stringify(link).slice(0, 160)}`);
  const html = await (await pedir(link.url, undefined, jogo)).text();
  const uploads = lerUploadsItch(html);
  if (!uploads.length) throw new Error('a página de downloads do itch.io veio sem arquivos');
  const quero = new RegExp(formato.replace(/[^a-z0-9]/gi, ''), 'i');
  const escolhido = uploads.find((u) => quero.test(u.nome)) ?? uploads.find((u) => /standard/i.test(u.nome)) ?? uploads[0];
  // Com source=game_download e a chave da página, o itch.io respondeu "invalid key" (29/10/2026); para pacote grátis
  // o pedido que o botão da página do jogo faz (source=view_game) devolve o endereço do arquivo.
  const arq = (await (
    await pedir(`${jogo}/file/${escolhido.id}?source=view_game&as_props=1&after_download_lightbox=true`, `csrf_token=${encodeURIComponent(csrf)}`, jogo)
  ).json()) as { url?: string };
  if (!arq?.url) throw new Error(`o itch.io não deu o endereço do arquivo: ${JSON.stringify(arq).slice(0, 160)}`);
  const destino = path.join(pasta, nomeSeguro(escolhido.nome, 'pacote.zip'));
  await ctx.http.arquivo(arq.url, destino, { cabecalhos: { 'User-Agent': NAVEGADOR } });
  return { arquivo: destino, nome: escolhido.nome };
}

export const quaternius: Conector = {
  nome: 'quaternius',
  titulo: 'Quaternius',
  site: SITE,
  tipos: ['pack', 'modelo'],
  licencaTipica: 'CC0 nos pacotes antigos; Quaternius Asset License v1.0 nos novos (desde 28/08/2026)',

  pronto: () => ({ busca: true, download: true }),

  async buscar(consulta, { limite }, ctx) {
    const achados = (await pacotes(ctx)).filter((p) => temTodas(consulta, `${p.titulo} ${p.tags.join(' ')} ${p.palavras}`)).slice(0, limite);
    return emLotes(achados, 6, async (p) => paraAchado(p, await paginaDoPacote(p.slug, ctx).catch(() => undefined)));
  },

  async ver(id, ctx) {
    return { ...(await paginaDoPacote(id, ctx)) };
  },

  async baixar(id, { formato = 'gltf', pasta }, ctx) {
    const pg = await paginaDoPacote(id, ctx);
    if (pg.drive) {
      const arquivos = await arquivosDoDrive(pg.drive, formato, ctx);
      if (!arquivos.length) throw new Error('a pasta do Google Drive veio vazia');
      // Cada chamada trabalha no máximo TEMPO_POR_CHAMADA, para caber no limite de espera do MCP; o resto fica para a
      // próxima chamada, que pula o que já veio certo.
      const ate = Date.now() + TEMPO_POR_CHAMADA;
      const salvos: string[] = [];
      const faltam: string[] = [];
      for (const a of arquivos) {
        const destino = path.join(pasta, a.rel);
        if (jaTem(destino)) {
          salvos.push(destino);
          continue;
        }
        if (Date.now() < ate && (await baixarDoDrive(a.id, destino, ctx, ate))) salvos.push(destino);
        else faltam.push(a.rel);
        await new Promise((r) => setTimeout(r, 300));
      }
      if (faltam.length) {
        return {
          arquivos: salvos,
          formato,
          incompleto: {
            faltam,
            total: arquivos.length,
            motivo: salvos.length
              ? 'o Google Drive limita a velocidade ("Quota exceeded") e cada chamada trabalha no máximo 40 s'
              : 'o Google Drive recusou todos os pedidos desta chamada ("Quota exceeded"): ele barra quem baixa muito em pouco tempo; espere alguns minutos antes de chamar de novo',
          },
        };
      }
      const txt = salvos.find((f) => /license\.txt$/i.test(f));
      const licenca = (txt && licencaDoTexto(fs.readFileSync(txt, 'utf8'))) || pg.licenca;
      return { arquivos: salvos, formato, licenca, nota: `${salvos.length} arquivos da pasta do Google Drive (formato ${formato})` };
    }
    if (pg.itch) {
      const r = await baixarDoItch(pg.itch, formato, pasta, ctx);
      return { arquivos: [r.arquivo], formato: 'zip', licenca: pg.licenca, nota: `"${r.nome}" do itch.io (zip, não extraído; a licença do pacote vem dentro)` };
    }
    throw new Error('a página do pacote não tem link do Google Drive nem do itch.io');
  },
};
