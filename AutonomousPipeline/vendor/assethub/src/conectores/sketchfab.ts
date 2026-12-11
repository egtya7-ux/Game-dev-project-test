import path from 'node:path';
import { nomeSeguro, qs } from '../http';
import { lerLicenca } from '../licenca';
import type { Achado, Conector, Contexto } from '../tipos';

// Base: dcc-mcp/dcc-asset-sketchfab @bdfc6f2 (MIT). Busca pública na API oficial (Data API v3), só modelos baixáveis.
// O download pede o token da conta (https://sketchfab.com/settings/password → API token).

const API = 'https://api.sketchfab.com/v3';

function autorizacao(ctx: Contexto): Record<string, string> {
  const t = ctx.cfg.sketchfab.token;
  if (!t) return {};
  return { Authorization: /^(Bearer|Token) /.test(t) ? t : `Token ${t}` };
}

function miniatura(m: any): string | undefined {
  const imgs: any[] = m.thumbnails?.images ?? [];
  const boas = imgs.filter((i) => i.width >= 256).sort((a, b) => a.width - b.width);
  return (boas[0] ?? imgs[0])?.url;
}

function paraAchado(m: any): Achado {
  const id = String(m.uid);
  return {
    ref: `sketchfab:${id}`,
    fonte: 'sketchfab',
    id,
    nome: String(m.name || id),
    tipo: 'modelo',
    pagina: m.viewerUrl,
    miniatura: miniatura(m),
    autor: m.user?.displayName || m.user?.username,
    licenca: lerLicenca(m.license?.label, 'https://sketchfab.com/licenses'),
    custo: { creditos: 0 },
    formatos: Object.keys(m.archives ?? {}).filter((f) => f !== 'source'),
    // A API chama de faceCount; nos modelos do Sketchfab é a contagem de triângulos.
    triangulos: typeof m.faceCount === 'number' ? m.faceCount : undefined,
    animado: Number(m.animationCount ?? 0) > 0,
    tags: [...(m.categories ?? []).map((c: any) => c.name), ...(m.tags ?? []).map((t: any) => t.name)],
    extra: { curtidas: m.likeCount, vistas: m.viewCount },
  };
}

export const sketchfab: Conector = {
  nome: 'sketchfab',
  titulo: 'Sketchfab',
  site: 'https://sketchfab.com',
  tipos: ['modelo'],
  licencaTipica: 'por modelo (CC0, CC BY e variantes, Standard)',

  pronto(ctx) {
    return ctx.cfg.sketchfab.token
      ? { busca: true, download: true }
      : { busca: true, download: false, motivo: 'para baixar, ponha o API token do Sketchfab em sketchfab.token no config.local.json' };
  },

  async buscar(consulta, { limite }, ctx) {
    const achados: Achado[] = [];
    let url: string | null =
      `${API}/search` + qs({ type: 'models', downloadable: true, archives_flavours: true, q: consulta, count: Math.min(24, limite) });
    while (url && achados.length < limite) {
      const d: any = await ctx.http.json(url, { cabecalhos: autorizacao(ctx) });
      achados.push(...(d.results ?? []).map(paraAchado));
      url = d.next ?? null;
    }
    return achados.slice(0, limite);
  },

  async ver(id, ctx) {
    return ctx.http.json(`${API}/models/${id}` + qs({ archives_flavours: true }), { cabecalhos: autorizacao(ctx) });
  },

  async baixar(id, { formato = 'glb', pasta }, ctx) {
    const d = await ctx.http.json(`${API}/models/${id}/download`, { cabecalhos: autorizacao(ctx) });
    const alvo = d?.[formato];
    if (!alvo?.url) throw new Error(`o Sketchfab não tem ${formato} para ${id}; tem: ${Object.keys(d ?? {}).join(', ')}`);
    const m = await ctx.http.json(`${API}/models/${id}`).catch(() => ({}) as any);
    const ext = formato === 'glb' ? 'glb' : 'zip';
    const destino = path.join(pasta, `${nomeSeguro(m?.name || id)}.${ext}`);
    await ctx.http.arquivo(alvo.url, destino);
    return { arquivos: [destino], formato, nota: ext === 'zip' ? `${formato} dentro de um zip` : undefined };
  },
};
