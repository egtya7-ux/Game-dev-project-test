import { baixar, separarRef, type PedidoDownload } from './baixar';
import { buscarEmTodos, type PedidoBusca } from './busca';
import { lerConfig, type Config } from './config';
import { CONECTORES } from './conectores';
import { gravarGaleria } from './galeria';
import { httpReal, type Http } from './http';
import { Memoria } from './memoria';
import type { Achado, Conector, Contexto } from './tipos';

// As ações do AssetHub, sem MCP no meio: o servidor (index.ts), a linha de comando (cli.ts) e os testes usam isto.

export interface AssetHub {
  ctx: Contexto;
  memoria: Memoria;
  conectores: Conector[];
}

export function abrirAssetHub(opcoes: { cfg?: Config; http?: Http; conectores?: Conector[]; banco?: string } = {}): AssetHub {
  const cfg = opcoes.cfg ?? lerConfig();
  return {
    ctx: { cfg, http: opcoes.http ?? httpReal },
    memoria: new Memoria(opcoes.banco ?? cfg.banco),
    conectores: opcoes.conectores ?? CONECTORES,
  };
}

/** O que vai para o agente por achado: o essencial para escolher, sem o JSON inteiro do site. */
export function resumo(a: Achado) {
  return {
    ref: a.ref,
    nome: a.nome,
    fonte: a.fonte,
    tipo: a.tipo,
    licenca: `${a.licenca.codigo} · ${a.licenca.comercial === 'sim' ? 'uso comercial' : a.licenca.comercial === 'nao' ? 'NÃO comercial' : 'confira'}${a.licenca.credito ? ' · dar crédito' : ''}`,
    aviso: a.licenca.aviso,
    custo: a.custo.creditos > 0 ? `${a.custo.creditos} ${a.custo.unidade ?? 'créditos'}` : 'grátis',
    triangulos: a.triangulos,
    animado: a.animado || undefined,
    autor: a.autor,
    pagina: a.pagina,
    miniatura: a.miniatura,
  };
}

export async function buscar(g: AssetHub, pedido: PedidoBusca & { galeria?: boolean; limiteTotal?: number }) {
  const r = await buscarEmTodos(g.conectores, pedido, g.ctx);
  const filtros = { tipo: pedido.tipo, uso: pedido.uso ?? 'qualquer', fontes: pedido.fontes };
  const buscaId = g.memoria.gravarBusca(pedido.consulta, filtros, r.achados, r.fontes);
  const quando = new Date().toISOString();
  const galeria = pedido.galeria === false ? undefined : gravarGaleria(g.ctx.cfg.pastaGalerias, pedido.consulta, quando, r.achados, r.fontes);
  const limite = pedido.limiteTotal ?? 40;
  return {
    busca_id: buscaId,
    consulta: pedido.consulta,
    total: r.achados.length,
    mostrando: Math.min(limite, r.achados.length),
    removidos_pela_licenca: r.removidosPelaLicenca || undefined,
    galeria,
    fontes: r.fontes,
    achados: r.achados.slice(0, limite).map(resumo),
  };
}

export async function ver(g: AssetHub, ref: string) {
  const { fonte, id } = separarRef(ref);
  const c = g.conectores.find((x) => x.nome === fonte);
  if (!c) throw new Error(`não conheço a fonte "${fonte}"`);
  const salvo = g.memoria.achado(ref);
  const doSite = c.ver ? await c.ver(id, g.ctx) : undefined;
  return { achado: salvo ? resumo(salvo) : undefined, licenca: salvo?.licenca, do_site: doSite };
}

export async function fontes(g: AssetHub, comSaldo = true) {
  return Promise.all(
    g.conectores.map(async (c) => {
      const p = c.pronto(g.ctx);
      const saldo = comSaldo && c.saldo && p.busca ? await c.saldo(g.ctx).catch((e) => ({ erro: String(e?.message ?? e) })) : undefined;
      return {
        fonte: c.nome,
        titulo: c.titulo,
        site: c.site,
        tipos: c.tipos,
        licenca_tipica: c.licencaTipica,
        busca: p.busca,
        download: p.download,
        motivo: p.motivo,
        download_pago: Boolean(c.custo),
        saldo,
      };
    }),
  );
}

export async function baixarRef(g: AssetHub, pedido: PedidoDownload) {
  return baixar(g.conectores, pedido, g.ctx, g.memoria);
}

export function galeriaDaBusca(g: AssetHub, buscaId?: number) {
  const id = buscaId ?? g.memoria.ultimaBusca();
  if (!id) throw new Error('ainda não houve busca');
  const b = g.memoria.achadosDaBusca(id);
  if (!b) throw new Error(`não achei a busca ${id}`);
  return { busca_id: id, galeria: gravarGaleria(g.ctx.cfg.pastaGalerias, b.consulta, b.quando, b.achados, b.fontes), total: b.achados.length };
}

export function historico(g: AssetHub, consulta: string, opcoes: { fonte?: string; comercial?: boolean; limite?: number }) {
  return g.memoria.historico(consulta, opcoes).map((a) => ({ ...resumo(a), vezes: a.vezes, visto_por_ultimo: a.ultima_vez }));
}

export function gastos(g: AssetHub) {
  return {
    gasto_hoje: g.memoria.gastoDoDia(),
    limite_do_dia: g.ctx.cfg.limiteCreditosPorDia,
    ultimos_downloads: g.memoria.downloads(20),
  };
}
