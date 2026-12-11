import type { Achado, Conector, Contexto, Tipo } from './tipos';

export type Uso = 'qualquer' | 'comercial' | 'cc0';

export interface PedidoBusca {
  consulta: string;
  fontes?: string[];
  tipo?: Tipo;
  uso?: Uso;
  limitePorFonte?: number;
  /** Tempo máximo por site, em milissegundos. */
  tempo?: number;
}

export interface EstadoFonte {
  fonte: string;
  ok: boolean;
  achados: number;
  ms: number;
  removidosPelaLicenca?: number;
  erro?: string;
  pulada?: string;
}

export interface ResultadoBusca {
  achados: Achado[];
  fontes: EstadoFonte[];
  removidosPelaLicenca: number;
}

function normal(s: string): string {
  return s
    .toLowerCase()
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '');
}

/** Relevância simples: palavra da consulta no nome vale mais que nas tags; nome exato vale mais ainda. */
export function pontuar(a: Achado, consulta: string): number {
  const palavras = normal(consulta).split(/\s+/).filter(Boolean);
  if (!palavras.length) return 0;
  const nome = normal(a.nome);
  const resto = normal([...(a.tags ?? []), a.autor ?? '', String(a.extra?.descricao ?? '')].join(' '));
  let p = 0;
  for (const w of palavras) {
    if (new RegExp(`\\b${w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`).test(nome)) p += 3;
    else if (nome.includes(w)) p += 2;
    else if (resto.includes(w)) p += 1;
  }
  if (nome === normal(consulta)) p += 2;
  return p / palavras.length;
}

function passaUso(a: Achado, uso: Uso): boolean {
  if (uso === 'cc0') return a.licenca.codigo === 'CC0';
  if (uso === 'comercial') return a.licenca.comercial === 'sim';
  return true;
}

async function comTempo<T>(p: Promise<T>, ms: number): Promise<T> {
  let t: NodeJS.Timeout | undefined;
  const limite = new Promise<never>((_, rej) => (t = setTimeout(() => rej(new Error(`passou de ${Math.round(ms / 1000)} s`)), ms)));
  try {
    return await Promise.race([p, limite]);
  } finally {
    clearTimeout(t);
  }
}

/**
 * Pergunta a todos os sites ao mesmo tempo. Um site que falha ou demora não derruba a busca: vira um estado com o erro.
 * A ordem final intercala os sites pela relevância, para um site grande não esconder os outros.
 */
export async function buscarEmTodos(conectores: Conector[], pedido: PedidoBusca, ctx: Contexto): Promise<ResultadoBusca> {
  const limite = Math.max(1, Math.min(pedido.limitePorFonte ?? 12, 60));
  const escolhidos = conectores.filter((c) => !pedido.fontes?.length || pedido.fontes.includes(c.nome));
  const estados: EstadoFonte[] = [];
  const listas = await Promise.all(
    escolhidos.map(async (c) => {
      const inicio = Date.now();
      if (pedido.tipo && !c.tipos.includes(pedido.tipo)) {
        estados.push({ fonte: c.nome, ok: true, achados: 0, ms: 0, pulada: `não tem ${pedido.tipo}` });
        return [] as Achado[];
      }
      const pronto = c.pronto(ctx);
      if (!pronto.busca) {
        estados.push({ fonte: c.nome, ok: false, achados: 0, ms: 0, pulada: pronto.motivo });
        return [] as Achado[];
      }
      try {
        const achados = await comTempo(c.buscar(pedido.consulta, { tipo: pedido.tipo, limite }, ctx), pedido.tempo ?? 25_000);
        // Pacote de modelos (Kenney, Quaternius) conta como modelo.
        const filtrados = achados
          .filter((a) => !pedido.tipo || a.tipo === pedido.tipo || (pedido.tipo === 'modelo' && a.tipo === 'pack'))
          .slice(0, limite);
        for (const a of filtrados) a.pontos = Math.round(pontuar(a, pedido.consulta) * 100) / 100;
        filtrados.sort((x, y) => (y.pontos ?? 0) - (x.pontos ?? 0));
        estados.push({ fonte: c.nome, ok: true, achados: filtrados.length, ms: Date.now() - inicio });
        return filtrados;
      } catch (e: any) {
        estados.push({ fonte: c.nome, ok: false, achados: 0, ms: Date.now() - inicio, erro: String(e?.message ?? e).slice(0, 300) });
        return [] as Achado[];
      }
    }),
  );

  const uso = pedido.uso ?? 'qualquer';
  let removidos = 0;
  const filtradas = listas.map((l) =>
    l.filter((a) => {
      const ok = passaUso(a, uso);
      if (!ok) {
        removidos++;
        const e = estados.find((x) => x.fonte === a.fonte);
        if (e) {
          e.achados--;
          e.removidosPelaLicenca = (e.removidosPelaLicenca ?? 0) + 1;
        }
      }
      return ok;
    }),
  );

  // Intercala: primeiro o melhor de cada site, depois o segundo melhor… Dentro de cada rodada, quem tem mais pontos vem antes.
  // Faz isso em duas camadas: antes o que tem a palavra no nome (pontos ≥ 2), depois o que só bateu em tag ou descrição.
  const achados: Achado[] = [];
  const vistos = new Set<string>();
  const camadas = [(a: Achado) => (a.pontos ?? 0) >= 2, (a: Achado) => (a.pontos ?? 0) < 2];
  for (const naCamada of camadas) {
    const listasDaCamada = filtradas.map((l) => l.filter(naCamada));
    for (let i = 0; listasDaCamada.some((l) => i < l.length); i++) {
      const rodada = listasDaCamada.map((l) => l[i]).filter((a): a is Achado => Boolean(a));
      rodada.sort((x, y) => (y.pontos ?? 0) - (x.pontos ?? 0));
      for (const a of rodada)
        if (!vistos.has(a.ref)) {
          vistos.add(a.ref);
          achados.push(a);
        }
    }
  }
  estados.sort((a, b) => escolhidos.findIndex((c) => c.nome === a.fonte) - escolhidos.findIndex((c) => c.nome === b.fonte));
  return { achados, fontes: estados, removidosPelaLicenca: removidos };
}
