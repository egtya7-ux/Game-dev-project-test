import path from 'node:path';
import type { Achado, Conector, Contexto } from '../tipos';
import { lembrar, temTodas } from './comum';

// Base: dcc-mcp/dcc-asset-nasa3d @9724a75 (MIT). Repositório github.com/nasa/NASA-3D-Resources; a lista é a árvore
// do git (uma chamada, guardada por 12 h). O download traz a pasta do modelo inteira (o .obj vem com .mtl e texturas).

const ARVORE = 'https://api.github.com/repos/nasa/NASA-3D-Resources/git/trees/master?recursive=1';
const CRU = 'https://raw.githubusercontent.com/nasa/NASA-3D-Resources/master/';
const EXT = /\.(glb|gltf|obj|fbx|stl|blend|3ds|dae)$/i;

interface Item {
  path: string;
  size: number;
  type: string;
}

let arvore: (() => Promise<Item[]>) | undefined;
function itens(ctx: Contexto): Promise<Item[]> {
  arvore ??= lembrar(12, async () => (await ctx.http.json(ARVORE, { cabecalhos: { Accept: 'application/vnd.github+json' } })).tree ?? []);
  return arvore();
}

function cru(p: string): string {
  return CRU + p.split('/').map(encodeURIComponent).join('/');
}

const IMAGEM = /\.(png|jpe?g|webp|gif)$/i;

/** A primeira imagem de cada pasta do repositório, que costuma ser a prévia do modelo. */
function previasPorPasta(todos: Item[]): Map<string, string> {
  const mapa = new Map<string, string>();
  for (const i of todos) {
    if (i.type !== 'blob' || !IMAGEM.test(i.path)) continue;
    const dir = i.path.split('/').slice(0, -1).join('/');
    if (!mapa.has(dir)) mapa.set(dir, i.path);
  }
  return mapa;
}

function paraAchado(i: Item, previas?: Map<string, string>): Achado {
  const partes = i.path.split('/');
  const arquivo = partes.pop()!;
  const pasta = partes.slice(-1)[0] ?? '';
  const previa = previas?.get(partes.join('/'));
  return {
    ref: `nasa:${i.path}`,
    fonte: 'nasa',
    id: i.path,
    nome: `${pasta.replace(/[-_]+/g, ' ')} · ${arquivo}`.trim(),
    tipo: 'modelo',
    pagina: `https://github.com/nasa/NASA-3D-Resources/blob/master/${i.path.split('/').map(encodeURIComponent).join('/')}`,
    miniatura: previa ? cru(previa) : undefined,
    autor: 'NASA',
    licenca: {
      codigo: 'NASA',
      original: 'NASA 3D Resources usage notice',
      comercial: 'sim',
      credito: false,
      aviso: 'livre de copyright, mas o símbolo e o nome da NASA não podem sugerir apoio ou aparecer como marca',
      url: 'https://www.nasa.gov/nasa-brand-center/images-and-media/',
    },
    custo: { creditos: 0 },
    formatos: [arquivo.split('.').pop()!.toLowerCase()],
    tags: partes,
    extra: { tamanho: i.size },
  };
}

export const nasa: Conector = {
  nome: 'nasa',
  titulo: 'NASA 3D Resources',
  site: 'https://github.com/nasa/NASA-3D-Resources',
  tipos: ['modelo'],
  licencaTipica: 'livre de copyright (regras da marca NASA)',

  pronto: () => ({ busca: true, download: true }),

  async buscar(consulta, { limite }, ctx) {
    const todos = await itens(ctx);
    const previas = previasPorPasta(todos);
    return todos
      .filter((i) => i.type === 'blob' && EXT.test(i.path) && temTodas(consulta, i.path.replace(/[-_/.]+/g, ' ')))
      .slice(0, limite * 2)
      .map((i) => paraAchado(i, previas));
  },

  async baixar(id, { pasta }, ctx) {
    const dir = id.split('/').slice(0, -1).join('/');
    const irmaos = (await itens(ctx)).filter((i) => i.type === 'blob' && i.path.startsWith(dir + '/') && !i.path.slice(dir.length + 1).includes('/'));
    const escolhidos = irmaos.length && irmaos.length <= 40 ? irmaos : [{ path: id, size: 0, type: 'blob' }];
    const salvos: string[] = [];
    for (const i of escolhidos) {
      const destino = path.join(pasta, i.path.slice(dir.length + 1));
      await ctx.http.arquivo(cru(i.path), destino);
      salvos.push(destino);
    }
    return { arquivos: salvos, formato: id.split('.').pop(), nota: `${salvos.length} arquivos da pasta ${dir}` };
  },
};
