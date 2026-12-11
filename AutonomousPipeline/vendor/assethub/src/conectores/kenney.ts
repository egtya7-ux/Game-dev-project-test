import path from 'node:path';
import { ErroHttp } from '../http';
import { CC0 } from '../licenca';
import type { Achado, Conector, Contexto } from '../tipos';
import { desescapar, lembrar, nomeDoArquivoNaUrl, temTodas } from './comum';

// Base: dcc-mcp/dcc-asset-kenney @8a4af6e (MIT), atualizado em 29/10/2026: o site não tem mais o link do zip na
// página; o botão "Continue without donating" pede um link assinado em /download-link/<hex de "assets/<slug>">.
// Não há API: a lista vem das páginas /assets/page:N (16 pacotes por página, ~15 páginas).

const SITE = 'https://kenney.nl';
const CARTAO =
  /<div class='asset'>\s*<a href='(https:\/\/kenney\.nl\/assets\/[^']+)'>\s*<div class='cover' style='background-image:url\("([^"]+)"\)'><\/div>\s*<\/a>\s*<h2><a href='[^']+'>([\s\S]*?)<\/a><\/h2>\s*<span[^>]*>([\s\S]*?)<\/span>\s*(?=<\/div>)/g;

interface Pacote {
  url: string;
  slug: string;
  capa: string;
  titulo: string;
  categorias: string[];
}

export function lerPagina(html: string): Pacote[] {
  const saida: Pacote[] = [];
  for (const m of html.matchAll(CARTAO)) {
    const url = m[1];
    saida.push({
      url,
      slug: url.split('/assets/')[1],
      capa: m[2],
      titulo: desescapar(m[3]),
      categorias: [...m[4].matchAll(/assets\/category:([^'"]+)/g)].map((c) => decodeURIComponent(c[1])),
    });
  }
  return saida;
}

let lista: (() => Promise<Pacote[]>) | undefined;
function pacotes(ctx: Contexto): Promise<Pacote[]> {
  lista ??= lembrar(12, async () => {
    // Cada página é tentada duas vezes; página que falha nas duas derruba a lista (vira erro na busca), porque uma
    // página vazia de verdade (depois da última) é diferente de uma página que não respondeu.
    // Depois da última página o site devolve 404 ou 500 (desde 29/10/2026; antes vinha 200 sem cartões): fim da lista.
    const fim = (e: unknown, n: number) => n > 1 && e instanceof ErroHttp && (e.status === 404 || e.status === 500);
    const pagina = async (n: number): Promise<Pacote[]> => {
      try {
        return lerPagina(await ctx.http.texto(`${SITE}/assets/page:${n}`));
      } catch (e) {
        if (fim(e, n)) return [];
        try {
          return lerPagina(await ctx.http.texto(`${SITE}/assets/page:${n}`, { tempo: 45_000 }));
        } catch (e2) {
          if (fim(e2, n)) return [];
          throw e2;
        }
      }
    };
    const todos: Pacote[] = [];
    for (let inicio = 1; inicio <= 40; inicio += 5) {
      const paginas = await Promise.all([0, 1, 2, 3, 4].map((i) => pagina(inicio + i)));
      for (const p of paginas) todos.push(...p);
      if (paginas.some((p) => p.length === 0)) break;
    }
    if (!todos.length) throw new Error('a lista da Kenney veio vazia (o site mudou ou não respondeu)');
    const vistos = new Set<string>();
    return todos.filter((p) => !vistos.has(p.slug) && vistos.add(p.slug));
  });
  return lista();
}

function paraAchado(p: Pacote): Achado {
  const tem3d = p.categorias.some((c) => /3d/i.test(c));
  return {
    ref: `kenney:${p.slug}`,
    fonte: 'kenney',
    id: p.slug,
    nome: p.titulo,
    tipo: tem3d ? 'pack' : 'outro',
    pagina: p.url,
    miniatura: p.capa,
    autor: 'Kenney',
    licenca: { ...CC0, aviso: 'não use o logo nem o nome Kenney como seu', url: 'https://kenney.nl/support' },
    custo: { creditos: 0 },
    formatos: ['zip'],
    tags: p.categorias,
  };
}

export const kenney: Conector = {
  nome: 'kenney',
  titulo: 'Kenney',
  site: SITE,
  tipos: ['pack', 'modelo', 'outro'],
  licencaTipica: 'CC0',

  pronto: () => ({ busca: true, download: true }),

  async buscar(consulta, { tipo }, ctx) {
    const todos = await pacotes(ctx);
    return todos
      .filter((p) => temTodas(consulta, `${p.titulo} ${p.slug.replace(/-/g, ' ')} ${p.categorias.join(' ')}`))
      .map(paraAchado)
      .filter((a) => !tipo || tipo === 'outro' || a.tipo === 'pack');
  },

  async baixar(id, { pasta }, ctx) {
    const hex = Buffer.from(`assets/${id}`, 'utf8').toString('hex');
    const d = await ctx.http.json(`${SITE}/download-link/${hex}`, { cabecalhos: { Referer: `${SITE}/assets/${id}` } });
    if (!d?.url) throw new Error(`a Kenney não devolveu o link de ${id}`);
    // O link assinado termina num hash sem extensão.
    const doLink = nomeDoArquivoNaUrl(d.url, '');
    const destino = path.join(pasta, /\.zip$/i.test(doLink) ? doLink : `kenney_${id}.zip`);
    await ctx.http.arquivo(d.url, destino);
    return { arquivos: [destino], formato: 'zip', nota: 'pacote inteiro (zip, não extraído)' };
  },
};
