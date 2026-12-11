import path from 'node:path';
import { nomeSeguro, qs } from '../http';
import { lerLicenca } from '../licenca';
import type { Achado, Conector } from '../tipos';

// Base: dcc-mcp/dcc-asset-google-scanned-objects @b84832a (MIT). Objetos reais escaneados pelo Google (Gazebo Fuel),
// CC BY 4.0, com textura de verdade. Busca no servidor; o download é o zip do modelo (SDF + OBJ/MTL + texturas).

const FUEL = 'https://fuel.gazebosim.org/1.0';
const DONO = 'GoogleResearch';

function paraAchado(m: any): Achado {
  const nome = String(m.name);
  const dono = String(m.owner || DONO);
  return {
    ref: `gso:${dono}/${nome}`,
    fonte: 'gso',
    id: `${dono}/${nome}`,
    nome: nome.replace(/_/g, ' '),
    tipo: 'modelo',
    pagina: `https://app.gazebosim.org/${dono}/fuel/models/${encodeURIComponent(nome)}`,
    miniatura: m.thumbnail_url ? `${FUEL}${m.thumbnail_url.startsWith('/') ? '' : '/'}${m.thumbnail_url}` : undefined,
    autor: dono,
    licenca: lerLicenca(m.license_name, m.license_url),
    custo: { creditos: 0 },
    formatos: ['obj', 'sdf'],
    tags: [...(m.categories ?? []), ...(m.tags ?? [])].map(String),
    extra: { descricao: m.description || undefined, tamanho: m.filesize },
  };
}

export const gso: Conector = {
  nome: 'gso',
  // A busca do Fuel traz modelos de vários donos (Google Research, OpenRobotics…), cada um com a sua licença.
  titulo: 'Gazebo Fuel (com os Google Scanned Objects)',
  site: 'https://app.gazebosim.org/GoogleResearch/fuel/collections/Scanned%20Objects%20by%20Google%20Research',
  tipos: ['modelo'],
  licencaTipica: 'CC BY 4.0',

  pronto: () => ({ busca: true, download: true }),

  async buscar(consulta, { limite }, ctx) {
    const d = await ctx.http.json(`${FUEL}/${DONO}/models` + qs({ per_page: Math.min(limite, 100), q: consulta }));
    return (Array.isArray(d) ? d : []).map(paraAchado);
  },

  async ver(id, ctx) {
    const [dono, nome] = id.split('/');
    return ctx.http.json(`${FUEL}/${dono}/models/${encodeURIComponent(nome)}`);
  },

  async baixar(id, { pasta }, ctx) {
    const [dono, nome] = id.split('/');
    const destino = path.join(pasta, `${nomeSeguro(nome)}.zip`);
    await ctx.http.arquivo(`${FUEL}/${dono}/models/${encodeURIComponent(nome)}.zip`, destino);
    return { arquivos: [destino], formato: 'zip', nota: 'SDF + OBJ/MTL + texturas dentro do zip' };
  },
};
