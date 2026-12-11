import path from 'node:path';
import { ErroHttp, nomeSeguro } from '../http';
import type { Achado, Conector, Contexto, Custo } from '../tipos';

// Biblioteca pública do Tripo Studio pela API interna do site (levantada com o reverse-api-engineer em 28–29/10/2026).
// Não é a API paga: usa o login do site (o cookie ory_kratos_session em tripo.sessao).
// Os Termos da Tripo (https://www.tripo3d.ai/terms) proíbem software automatizado e raspagem do site: o risco é da conta de quem usa.

const MS = 'https://msapi.tripo3d.ai/ms/web/api';
const API = 'https://api.tripo3d.ai/v2/studio';
const WHOAMI = `${API}/studio/whoami?tokenizeAs=default_jwt`;
const NAVEGADOR = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36';
const SITE = { Origin: 'https://studio.tripo3d.ai', Referer: 'https://studio.tripo3d.ai/', 'User-Agent': NAVEGADOR, Accept: 'application/json' };
const BUSCA = 'tripo.community.api.search';

// Medido em 29/10/2026 no extrato (txn/records): toda exportação cobra 5 créditos, mesmo quando o servidor já tinha o
// arquivo (cache_hit); só a exportação nova gasta também da cota mensal (Starter: 45).
export const CUSTO_TRIPO: Custo = {
  creditos: 5,
  unidade: 'créditos do Tripo',
  cota: '1 dos downloads do mês, se o modelo ainda não estiver pronto no servidor',
  nota: 'cobra 5 créditos mesmo quando o modelo já está pronto (medido em 29/10/2026)',
};

interface Jwt {
  valor: string;
  vence: number;
  uid: string;
}
const cache = new Map<string, Jwt>();

function claims(jwt: string): Record<string, any> {
  try {
    return JSON.parse(Buffer.from(jwt.split('.')[1], 'base64url').toString('utf8'));
  } catch {
    return {};
  }
}

async function jwt(ctx: Contexto, renovar = false): Promise<Jwt> {
  const sessao = ctx.cfg.tripo.sessao;
  const atual = cache.get(sessao);
  if (!renovar && atual && atual.vence - Date.now() / 1000 > 60) return atual;
  const r = await ctx.http.json(WHOAMI, { cabecalhos: { ...SITE, Cookie: `ory_kratos_session=${sessao}` } });
  if (!r?.tokenized) throw new Error('o Tripo não devolveu token: a sessão venceu? Grave um HAR novo logado e troque tripo.sessao');
  const c = claims(r.tokenized);
  const novo = { valor: r.tokenized, vence: Number(c.exp ?? 0), uid: String(c.sub ?? '') };
  cache.set(sessao, novo);
  return novo;
}

/**
 * Repete uma vez com token novo só quando o site responde 401 (login). 403 não repete: em 29/10/2026 o Tripo devolveu
 * 403 "task parallel limitation" (código 6105) e a repetição virou uma segunda exportação paga (o site cancelou as duas).
 */
async function comLogin<T>(ctx: Contexto, fazer: (t: Jwt) => Promise<T>): Promise<T> {
  try {
    return await fazer(await jwt(ctx));
  } catch (e) {
    if (e instanceof ErroHttp && e.status === 401) return fazer(await jwt(ctx, true));
    throw traduzir(e);
  }
}

/** Erros do Tripo que o usuário precisa entender. */
function traduzir(e: unknown): unknown {
  if (!(e instanceof ErroHttp)) return e;
  let codigo: number | undefined;
  try {
    codigo = JSON.parse(e.corpo)?.code;
  } catch {
    /* corpo não é JSON */
  }
  if (codigo === 6105)
    return new Error(
      'o Tripo recusou: a conta está no limite de tarefas ao mesmo tempo (tem geração rodando no Studio). Tente de novo quando ela terminar; o Tripo cancela a cobrança da tentativa recusada.',
    );
  return e;
}

function rest(ctx: Contexto, metodo: 'GET' | 'POST', caminho: string, json?: unknown): Promise<any> {
  return comLogin(ctx, async (t) => {
    const d = await ctx.http.json(`${API}/${caminho}`, {
      metodo,
      json,
      cabecalhos: { ...SITE, Authorization: `Bearer ${t.valor}`, 'x-tripo-device-id': ctx.cfg.tripo.dispositivo },
    });
    if (d?.code !== 0) throw new Error(`Tripo ${caminho}: ${JSON.stringify(d).slice(0, 200)}`);
    return d.data;
  });
}

function microsservico(ctx: Contexto, metodo: string, corpo: unknown): Promise<any> {
  return comLogin(ctx, async (t) => {
    const d = await ctx.http.json(MS, {
      json: corpo,
      cabecalhos: {
        ...SITE,
        'x-auth-token': t.valor,
        'x-uid': t.uid,
        'x-deviceid': ctx.cfg.tripo.dispositivo,
        'x-lang': 'en',
        'x-micro-service': BUSCA,
        'x-micro-method': `/${BUSCA}.${metodo}`,
      },
    });
    if (d?.error?.code) throw new Error(`Tripo busca: ${JSON.stringify(d.error).slice(0, 200)}`);
    return d;
  });
}

function paraAchado(it: any): Achado {
  const id = String(it.itemId);
  const tags = [it.category, it.style, it.useCase, ...(it.tags ?? []), ...(it.customTags ?? [])].filter(
    (x): x is string => typeof x === 'string' && x.length > 0,
  );
  return {
    ref: `tripo:${id}`,
    fonte: 'tripo',
    id,
    nome: String(it.title || it.bizInfo?.caption || id),
    tipo: 'modelo',
    pagina: `https://studio.tripo3d.ai/3d-model/${id}`,
    miniatura: it.cover?.[0]?.url,
    autor: it.author?.nickName,
    licenca: {
      codigo: 'termos-do-site',
      comercial: 'ver',
      credito: false,
      aviso: 'modelo público da comunidade Tripo; os termos não dizem se terceiros podem usar em jogo (não conferido)',
      url: 'https://www.tripo3d.ai/terms',
    },
    custo: CUSTO_TRIPO,
    formatos: ['glb', 'fbx', 'obj', 'stl', 'usdz'],
    tags: [...new Set(tags)],
    extra: { descricao: it.bizInfo?.caption || it.description || undefined, gerado_de: it.fromType },
  };
}

export const tripo: Conector = {
  nome: 'tripo',
  titulo: 'Tripo Studio (biblioteca pública)',
  site: 'https://studio.tripo3d.ai',
  tipos: ['modelo'],
  licencaTipica: 'termos do Tripo (não conferido para terceiros)',

  pronto(ctx) {
    if (!ctx.cfg.tripo.sessao) return { busca: false, download: false, motivo: 'falta tripo.sessao (cookie ory_kratos_session) no config.local.json' };
    return { busca: true, download: true };
  },

  async buscar(consulta, { limite }, ctx) {
    const achados: Achado[] = [];
    let pagina = '';
    while (achados.length < limite) {
      const d = await microsservico(ctx, 'SearchService/SearchItems', {
        appId: 'tripo',
        scope: 1,
        search: { filter: { itemTypes: ['project_3d'] }, pageSize: 20, pageToken: pagina, query: consulta, sort: 1 },
      });
      for (const it of d.items ?? []) if (!it.isNsfw) achados.push(paraAchado(it));
      pagina = d.nextPageToken ?? '';
      if (!pagina || !(d.items ?? []).length) break;
    }
    return achados.slice(0, limite);
  },

  async ver(id, ctx) {
    return rest(ctx, 'GET', `project/detail/v3/${id}?locale=en`);
  },

  async custo() {
    return CUSTO_TRIPO;
  },

  async saldo(ctx) {
    const pg = await rest(ctx, 'GET', 'user/profile/payment');
    const lim = await rest(ctx, 'GET', 'marketing/export-limit').catch(() => null);
    const c = lim?.export_limit;
    return {
      creditos: Number(pg?.wallet?.total_credit ?? NaN),
      unidade: 'créditos do Tripo',
      cota: c ? { usada: Number(c.used_count), total: Number(c.total_count), vence: c.expire_at } : undefined,
    };
  },

  async baixar(id, { formato = 'glb', pasta }, ctx) {
    const detalhe = await rest(ctx, 'GET', `project/detail/v3/${id}?locale=en`);
    const nome = String(detalhe?.project_name || id);
    const exp = await rest(ctx, 'POST', 'operation/export-public-model', {
      animate_in_place: false,
      animations: [],
      bake_animation_frame: 0,
      enable_bake_animation: false,
      export_orientation: '-y',
      export_vertex_colors: false,
      fbx_preset: 'blender',
      format: formato,
      model_version: 'default',
      name: nome,
      pack_uv: false,
      project_id: id,
      texture_packaging: 'zip',
      texture_size: 2048,
      with_animation: false,
    });
    let url: string | undefined = exp?.model_url;
    const pronto = Boolean(url);
    if (!url) {
      const op = String(exp?.operation_id || exp?.operator_id);
      const fim = Date.now() + 300_000;
      for (;;) {
        const [st] = (await rest(ctx, 'POST', 'progress', { ids: [op] })) ?? [];
        if (st?.status === 'success') break;
        if (['failed', 'cancelled', 'banned'].includes(st?.status)) throw new Error(`exportação do Tripo falhou: ${JSON.stringify(st)}`);
        if (Date.now() > fim) throw new Error('a exportação do Tripo passou de 5 minutos');
        await new Promise((r) => setTimeout(r, 1500));
      }
      url = (await rest(ctx, 'POST', 'operation/download_with_name', { file_name: nome, operator_id: op }))?.model_url;
    }
    if (!url) throw new Error('o Tripo não devolveu o endereço do arquivo');
    const ext = /\.(\w+)\?/.exec(url)?.[1] ?? formato;
    const destino = path.join(pasta, `${nomeSeguro(nome, id)}.${ext}`);
    await ctx.http.arquivo(url, destino);
    return { arquivos: [destino], formato: ext, nota: pronto ? 'já estava pronto no servidor (não gastou da cota do mês)' : 'exportação nova' };
  },
};
