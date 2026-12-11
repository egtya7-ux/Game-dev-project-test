// Peças que vários conectores usam.

function vazio(v: unknown): boolean {
  if (Array.isArray(v)) return v.length === 0;
  return Boolean(v) && typeof v === 'object' && Object.keys(v as object).length === 0;
}

/**
 * Guarda um valor caro (a lista inteira de um site) por algumas horas, para a busca não baixar tudo de novo.
 * Erro e lista vazia nunca ficam guardados: em 29/10/2026 uma falha passageira da Kenney virou "nenhum achado" por 12 h.
 */
export function lembrar<T>(horas: number, carregar: () => Promise<T>): () => Promise<T> {
  let valor: T | undefined;
  let quando = 0;
  let carregando: Promise<T> | undefined;
  return async () => {
    if (valor !== undefined && Date.now() - quando < horas * 3_600_000) return valor;
    if (!carregando) {
      carregando = carregar()
        .then((v) => {
          if (!vazio(v)) {
            valor = v;
            quando = Date.now();
          }
          return v;
        })
        .finally(() => (carregando = undefined));
    }
    return carregando;
  };
}

export function semAcento(s: string): string {
  return s
    .toLowerCase()
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '');
}

/** Todas as palavras da consulta aparecem no texto (sem acento, sem maiúscula). Consulta vazia passa tudo. */
export function temTodas(consulta: string, texto: string): boolean {
  const t = semAcento(texto);
  return semAcento(consulta)
    .split(/\s+/)
    .filter(Boolean)
    .every((p) => t.includes(p));
}

export function desescapar(s: string): string {
  return s
    .replace(/<[^>]+>/g, '')
    .replace(/&amp;/g, '&')
    .replace(/&quot;/g, '"')
    .replace(/&#0?39;|&apos;/g, "'")
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&middot;/g, '·')
    .replace(/&bull;/g, '•')
    .replace(/\s+/g, ' ')
    .trim();
}

/** Roda em paralelo com no máximo n de uma vez, mantendo a ordem. */
export async function emLotes<T, R>(itens: T[], n: number, fazer: (t: T, i: number) => Promise<R>): Promise<R[]> {
  const saida: R[] = new Array(itens.length);
  let proximo = 0;
  await Promise.all(
    Array.from({ length: Math.min(n, itens.length) }, async () => {
      while (proximo < itens.length) {
        const i = proximo++;
        saida[i] = await fazer(itens[i], i);
      }
    }),
  );
  return saida;
}

export function nomeDoArquivoNaUrl(url: string, padrao: string): string {
  try {
    const u = new URL(url);
    const pelaQuery = u.searchParams.get('file');
    const base = pelaQuery || decodeURIComponent(u.pathname.split('/').pop() || '');
    return base || padrao;
  } catch {
    return padrao;
  }
}
