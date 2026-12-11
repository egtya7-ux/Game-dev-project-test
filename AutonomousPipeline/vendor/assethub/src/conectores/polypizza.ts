import path from 'node:path';
import { nomeSeguro, qs } from '../http';
import { lerLicenca } from '../licenca';
import type { Achado, Conector, Contexto, Licenca } from '../tipos';
import { desescapar, emLotes } from './comum';

// Base: dcc-mcp/dcc-asset-poly-pizza @898cbbd (MIT). Low poly (muito do acervo do antigo Google Poly), CC0 ou CC BY.
// Dois caminhos:
// - com a chave (https://poly.pizza/settings/api): a API oficial;
// - sem chave (29/10/2026): as páginas públicas do site. A busca /search/<termo> lista os modelos; a página
//   /m/<id> traz autor, licença, triângulos e o .glb no CDN static.poly.pizza.

const API = 'https://api.poly.pizza/v1.1';
const SITE = 'https://poly.pizza';
const NAVEGADOR = { 'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36' };
const CARTAO = /<a href="\/m\/([A-Za-z0-9_-]+)"><div class="MuiCardMedia-root" title="([^"]*)"[\s\S]*?<img src="(https:\/\/static\.poly\.pizza\/[^"]+)"/g;
const TRIANGULO = 'M12 7.77L18.39 18H5.61L12 7.77M12 4L2 20h20L12 4z">';

function cab(ctx: Contexto): Record<string, string> {
  return { 'X-Auth-Token': ctx.cfg.polypizza.chave, Accept: 'application/json' };
}

function primeiro(o: any, ...chaves: string[]): any {
  for (const k of chaves) if (o?.[k] !== undefined && o[k] !== null) return o[k];
  return undefined;
}

function nomeDe(v: any): string | undefined {
  if (v && typeof v === 'object') return primeiro(v, 'Username', 'Name', 'username', 'name', 'Title', 'title', 'Slug', 'slug');
  return v === undefined ? undefined : String(v);
}

const LIC_SITE: Licenca = {
  codigo: 'CC0 ou CC-BY',
  comercial: 'sim',
  credito: true,
  aviso: 'o Poly Pizza só tem CC0 e CC BY; a exata está na página do modelo',
  url: 'https://poly.pizza/faq',
};

/** Item da API oficial. */
function daApi(m: any): Achado {
  const id = String(primeiro(m, 'ID', 'Id', 'id'));
  const lic = nomeDe(primeiro(m, 'Licence', 'License', 'licence', 'license'));
  const codigoLic = lic === '1' ? 'CC0' : lic === '0' ? 'CC-BY 4.0' : lic;
  const tris = primeiro(m, 'Tri Count', 'TriCount', 'triangle_count');
  return {
    ref: `polypizza:${id}`,
    fonte: 'polypizza',
    id,
    nome: String(primeiro(m, 'Title', 'title') ?? id),
    tipo: 'modelo',
    pagina: primeiro(m, 'URL', 'Url', 'Permalink', 'url', 'permalink') ?? `${SITE}/m/${id}`,
    miniatura: primeiro(m, 'Thumbnail', 'thumbnail'),
    autor: nomeDe(primeiro(m, 'Creator', 'creator')),
    licenca: lerLicenca(codigoLic, 'https://poly.pizza/faq'),
    custo: { creditos: 0 },
    formatos: ['glb'],
    triangulos: tris !== undefined ? Number(tris) : undefined,
    animado: Boolean(primeiro(m, 'Animated', 'animated')),
    tags: [nomeDe(primeiro(m, 'Category', 'category')), ...(primeiro(m, 'Tags', 'tags') ?? [])].filter(Boolean) as string[],
    extra: { download: primeiro(m, 'Download', 'download') },
  };
}

export function lerBusca(html: string): { id: string; titulo: string; miniatura: string }[] {
  const vistos = new Set<string>();
  const saida: { id: string; titulo: string; miniatura: string }[] = [];
  for (const m of html.matchAll(CARTAO)) {
    if (vistos.has(m[1])) continue;
    vistos.add(m[1]);
    saida.push({ id: m[1], titulo: desescapar(m[2]), miniatura: m[3] });
  }
  return saida;
}

export interface PaginaModelo {
  autor?: string;
  licenca: Licenca;
  triangulos?: number;
  glb?: string;
}

export function lerPaginaModelo(html: string): PaginaModelo {
  const autor = /property="og:title" content="[^"]*? - Free Model By ([^"]+)"/.exec(html)?.[1];
  const textoLic = /format • (?:<[^>]+>)*([^<]+)/.exec(html)?.[1]?.trim();
  const i = html.indexOf(TRIANGULO);
  const bruto = i >= 0 ? /^[^0-9]*?([\d.,]+)\s*(k?)/i.exec(html.slice(i + TRIANGULO.length, i + TRIANGULO.length + 80).replace(/<[^>]+>/g, ' ')) : null;
  const triangulos = bruto ? Math.round(parseFloat(bruto[1].replace(/,/g, '')) * (bruto[2] ? 1000 : 1)) : undefined;
  return {
    autor: autor ? desescapar(autor) : undefined,
    licenca: textoLic ? lerLicenca(textoLic, 'https://poly.pizza/faq') : LIC_SITE,
    triangulos: Number.isFinite(triangulos) ? triangulos : undefined,
    glb: /https:\/\/static\.poly\.pizza\/[^"'\\\s]+\.glb/.exec(html)?.[0],
  };
}

async function buscarNoSite(consulta: string, limite: number, ctx: Contexto): Promise<Achado[]> {
  const html = await ctx.http.texto(`${SITE}/search/${encodeURIComponent(consulta)}`, { cabecalhos: NAVEGADOR });
  const cartoes = lerBusca(html).slice(0, limite);
  return emLotes(cartoes, 6, async (c) => {
    const p = await ctx.http
      .texto(`${SITE}/m/${c.id}`, { cabecalhos: NAVEGADOR })
      .then(lerPaginaModelo)
      .catch((): PaginaModelo => ({ licenca: LIC_SITE }));
    return {
      ref: `polypizza:${c.id}`,
      fonte: 'polypizza',
      id: c.id,
      nome: c.titulo || c.id,
      tipo: 'modelo',
      pagina: `${SITE}/m/${c.id}`,
      miniatura: c.miniatura,
      autor: p.autor,
      licenca: p.licenca,
      custo: { creditos: 0 },
      formatos: ['glb'],
      triangulos: p.triangulos,
      extra: { download: p.glb },
    } satisfies Achado;
  });
}

export const polypizza: Conector = {
  nome: 'polypizza',
  titulo: 'Poly Pizza',
  site: SITE,
  tipos: ['modelo'],
  licencaTipica: 'CC0 ou CC BY (por modelo)',

  pronto: () => ({ busca: true, download: true }),

  async buscar(consulta, { limite }, ctx) {
    if (!ctx.cfg.polypizza.chave) return buscarNoSite(consulta, limite, ctx);
    const achados: Achado[] = [];
    for (let pagina = 0; achados.length < limite && pagina < 5; pagina++) {
      const d = await ctx.http.json(`${API}/search/${encodeURIComponent(consulta)}` + qs({ Limit: 32, Page: pagina }), { cabecalhos: cab(ctx) });
      const r = d.results ?? [];
      achados.push(...r.map(daApi));
      if (r.length < 32) break;
    }
    return achados.slice(0, limite);
  },

  async ver(id, ctx) {
    if (!ctx.cfg.polypizza.chave) return { ...lerPaginaModelo(await ctx.http.texto(`${SITE}/m/${id}`, { cabecalhos: NAVEGADOR })) };
    return ctx.http.json(`${API}/model/${encodeURIComponent(id)}`, { cabecalhos: cab(ctx) });
  },

  async baixar(id, { pasta }, ctx) {
    let url: string | undefined;
    let titulo = id;
    let licenca: Licenca | undefined;
    if (ctx.cfg.polypizza.chave) {
      const m = await ctx.http.json(`${API}/model/${encodeURIComponent(id)}`, { cabecalhos: cab(ctx) });
      url = primeiro(m, 'Download', 'download');
      titulo = String(primeiro(m, 'Title', 'title') ?? id);
    } else {
      const html = await ctx.http.texto(`${SITE}/m/${id}`, { cabecalhos: NAVEGADOR });
      const p = lerPaginaModelo(html);
      url = p.glb;
      licenca = p.licenca;
      titulo = desescapar(/property="og:title" content="([^"]+?)(?: - Free Model By [^"]*)?"/.exec(html)?.[1] ?? id);
    }
    if (!url || !/^https:\/\/([a-z0-9-]+\.)*poly\.pizza\//i.test(url)) throw new Error(`endereço de download inesperado do Poly Pizza: ${url}`);
    const destino = path.join(pasta, `${nomeSeguro(titulo)}.glb`);
    await ctx.http.arquivo(url, destino, { cabecalhos: { Accept: 'model/gltf-binary', ...NAVEGADOR } });
    return { arquivos: [destino], formato: 'glb', licenca };
  },
};
