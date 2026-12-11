import path from 'node:path';
import { qs } from '../http';
import { CC0 } from '../licenca';
import type { Achado, Conector, Tipo } from '../tipos';
import { nomeDoArquivoNaUrl } from './comum';

// Base: dcc-mcp/dcc-asset-ambientcg @207d608 (MIT). Busca no servidor; o download é um zip por resolução e formato.

const API = 'https://ambientcg.com/api/v3/assets';
const CAB = { Referer: 'https://ambientcg.com/' };
const CAMPOS = 'type,title,url,tags,dimensions,downloads,thumbnails';
const TIPO_API: Partial<Record<Tipo, string>> = { modelo: '3d-model', material: 'material', hdri: 'hdri' };

function tipoNosso(t: string): Tipo {
  if (t === '3d-model') return 'modelo';
  if (t === 'material' || t === 'decal' || t === 'atlas' || t === 'terrain') return 'material';
  if (t === 'hdri') return 'hdri';
  return 'outro';
}

function paraAchado(a: any): Achado {
  const id = String(a.id);
  const th = a.thumbnails ?? {};
  return {
    ref: `ambientcg:${id}`,
    fonte: 'ambientcg',
    id,
    nome: String(a.title || id),
    tipo: tipoNosso(String(a.type)),
    pagina: a.url || `https://ambientcg.com/a/${id}`,
    miniatura: th['256-PNG'] || th['512-PNG'] || th['256-WEBP'],
    licenca: { ...CC0, url: 'https://docs.ambientcg.com/license/' },
    custo: { creditos: 0 },
    formatos: [...new Set((a.downloads ?? []).map((d: any) => String(d.attributes)))] as string[],
    tags: a.tags ?? [],
  };
}

export const ambientcg: Conector = {
  nome: 'ambientcg',
  titulo: 'ambientCG',
  site: 'https://ambientcg.com',
  tipos: ['material', 'hdri', 'modelo'],
  licencaTipica: 'CC0',

  pronto: () => ({ busca: true, download: true }),

  async buscar(consulta, { tipo, limite }, ctx) {
    if (tipo && !TIPO_API[tipo]) return [];
    const d = await ctx.http.json(
      API + qs({ q: consulta, type: tipo ? TIPO_API[tipo] : undefined, sort: 'popular', limit: Math.min(limite, 50), include: CAMPOS }),
      { cabecalhos: CAB },
    );
    return (d.assets ?? []).map(paraAchado);
  },

  async ver(id, ctx) {
    const d = await ctx.http.json(API + qs({ id, limit: 1, include: CAMPOS }), { cabecalhos: CAB });
    return d.assets?.[0] ?? {};
  },

  async baixar(id, { formato = 'JPG', resolucao = '2K', pasta }, ctx) {
    const d = await ctx.http.json(API + qs({ id, limit: 1, include: CAMPOS }), { cabecalhos: CAB });
    const linhas: any[] = d.assets?.[0]?.downloads ?? [];
    const quero = `${resolucao}-${formato}`.toLowerCase();
    const linha = linhas.find((l) => String(l.attributes).toLowerCase() === quero) ?? linhas.find((l) => /2k/i.test(l.attributes)) ?? linhas[0];
    if (!linha?.url) throw new Error(`o ambientCG não tem download para ${id}`);
    const destino = path.join(pasta, nomeDoArquivoNaUrl(linha.url, `${id}_${linha.attributes}.zip`));
    await ctx.http.arquivo(linha.url, destino, { cabecalhos: CAB });
    return { arquivos: [destino], formato: String(linha.extension || 'zip'), nota: `variante ${linha.attributes} (zip, não extraído)` };
  },
};
