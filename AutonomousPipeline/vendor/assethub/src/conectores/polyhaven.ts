import path from 'node:path';
import { CC0 } from '../licenca';
import type { Achado, Conector, Contexto, Tipo } from '../tipos';
import { lembrar, temTodas } from './comum';

// Base: dcc-mcp/dcc-asset-polyhaven @916897d (MIT). A API devolve o catálogo inteiro de um tipo; o filtro é local.
// A API é aberta desde 18/07/2026 e pede crédito visível ao Poly Haven a quem a usa (pesquisa de 28/10/2026).

const API = 'https://api.polyhaven.com';
const CAB = { 'User-Agent': 'assethub/0.1 (+https://github.com/FFloriani/assethub)' };
const TIPO_API: Record<string, string> = { modelo: 'models', hdri: 'hdris', material: 'textures' };
const TIPO_NOSSO: Record<string, Tipo> = { models: 'modelo', hdris: 'hdri', textures: 'material' };

const catalogos: Record<string, () => Promise<Record<string, any>>> = {};
function catalogo(ctx: Contexto, t: string): Promise<Record<string, any>> {
  catalogos[t] ??= lembrar(6, () => ctx.http.json(`${API}/assets?t=${t}`, { cabecalhos: CAB }));
  return catalogos[t]();
}

function paraAchado(id: string, m: any, t: string): Achado {
  const tipo = TIPO_NOSSO[t];
  return {
    ref: `polyhaven:${id}`,
    fonte: 'polyhaven',
    id,
    nome: String(m.name || id),
    tipo,
    pagina: `https://polyhaven.com/a/${id}`,
    miniatura: m.thumbnail_url,
    autor: m.authors ? Object.keys(m.authors).join(', ') : undefined,
    licenca: { ...CC0, url: 'https://polyhaven.com/license' },
    custo: { creditos: 0 },
    formatos: tipo === 'hdri' ? ['hdr', 'exr'] : ['gltf', 'fbx', 'blend', 'usd'],
    triangulos: typeof m.polycount === 'number' ? m.polycount : undefined,
    tags: [...(m.categories ?? []), ...(m.tags ?? [])],
    extra: { resolucao_maxima: m.max_resolution, downloads: m.download_count },
  };
}

export const polyhaven: Conector = {
  nome: 'polyhaven',
  titulo: 'Poly Haven',
  site: 'https://polyhaven.com',
  tipos: ['modelo', 'hdri', 'material'],
  licencaTipica: 'CC0',

  pronto: () => ({ busca: true, download: true }),

  async buscar(consulta, { tipo, limite }, ctx) {
    const tipos = tipo ? [TIPO_API[tipo]].filter(Boolean) : ['models', 'textures', 'hdris'];
    const saida: Achado[] = [];
    for (const t of tipos) {
      const cat = await catalogo(ctx, t);
      for (const [id, m] of Object.entries(cat)) {
        const texto = [id, m.name, ...(m.tags ?? []), ...(m.categories ?? [])].join(' ');
        if (temTodas(consulta, texto)) saida.push(paraAchado(id, m, t));
      }
    }
    return saida.slice(0, Math.max(limite * 3, limite));
  },

  async ver(id, ctx) {
    return ctx.http.json(`${API}/info/${id}`, { cabecalhos: CAB });
  },

  async baixar(id, { formato, resolucao = '2k', pasta }, ctx) {
    const info = await ctx.http.json(`${API}/info/${id}`, { cabecalhos: CAB });
    const arquivos = await ctx.http.json(`${API}/files/${id}`, { cabecalhos: CAB });
    const ehHdri = info?.type === 0;
    const fmt = formato || (ehHdri ? 'hdr' : 'gltf');
    const grupo = ehHdri ? arquivos.hdri : arquivos[fmt];
    if (!grupo) throw new Error(`o Poly Haven não tem ${fmt} para ${id}; tem: ${Object.keys(arquivos).join(', ')}`);
    const res = grupo[resolucao] ? resolucao : Object.keys(grupo).sort()[0];
    const variante = grupo[res]?.[fmt];
    if (!variante?.url) throw new Error(`sem arquivo ${fmt} ${res} para ${id}`);
    const salvos: string[] = [];
    const principal = path.join(pasta, decodeURIComponent(variante.url.split('/').pop()));
    await ctx.http.arquivo(variante.url, principal, { cabecalhos: CAB });
    salvos.push(principal);
    for (const [rel, dep] of Object.entries<any>(variante.include ?? {})) {
      const destino = path.join(pasta, rel);
      if (!destino.startsWith(path.resolve(pasta))) continue;
      await ctx.http.arquivo(dep.url, destino, { cabecalhos: CAB });
      salvos.push(destino);
    }
    return { arquivos: salvos, formato: fmt, nota: `resolução ${res}` };
  },
};
