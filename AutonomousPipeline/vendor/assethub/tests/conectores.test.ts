import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import type { Config } from '../src/config';
import { ambientcg } from '../src/conectores/ambientcg';
import { gso } from '../src/conectores/gso';
import { nasa } from '../src/conectores/nasa';
import { polyhaven } from '../src/conectores/polyhaven';
import { polypizza } from '../src/conectores/polypizza';
import { sketchfab } from '../src/conectores/sketchfab';
import { tripo } from '../src/conectores/tripo';
import { ErroHttp, type Http, type PedidoHttp } from '../src/http';
import type { Contexto } from '../src/tipos';

// Respostas de exemplo com os campos reais de cada site (vistos ao vivo em 29/10/2026). O Poly Pizza não foi visto ao
// vivo (sem chave): os campos vêm do conector MIT do dcc-mcp.

type Rota = [RegExp, (url: string, p?: PedidoHttp) => unknown];

function falso(rotas: Rota[]) {
  const chamadas: { url: string; p?: PedidoHttp }[] = [];
  const achar = (url: string) => {
    const r = rotas.find(([re]) => re.test(url));
    if (!r) throw new Error(`sem rota para ${url}`);
    return r[1];
  };
  const http: Http = {
    async json(url, p) {
      chamadas.push({ url, p });
      return achar(url)(url, p) as any;
    },
    async texto(url, p) {
      chamadas.push({ url, p });
      return achar(url)(url, p) as any;
    },
    async arquivo(url, destino, p) {
      chamadas.push({ url, p });
      fs.mkdirSync(path.dirname(destino), { recursive: true });
      fs.writeFileSync(destino, String(achar(url)(url, p) ?? 'x'));
      return 1;
    },
  };
  return { http, chamadas };
}

function contexto(http: Http, extra: Partial<Config> = {}): Contexto {
  const raiz = fs.mkdtempSync(path.join(os.tmpdir(), 'assethub-c-'));
  return {
    http,
    cfg: {
      raiz,
      pastaDownloads: path.join(raiz, 'downloads'),
      pastaGalerias: path.join(raiz, 'galerias'),
      banco: ':memory:',
      limiteCreditosPorDia: 25,
      tripo: { sessao: '', dispositivo: 'dev' },
      sketchfab: { token: '' },
      polypizza: { chave: '' },
      smithsonian: { chave: 'DEMO_KEY' },
      ...extra,
    },
  };
}

function jwt(sub: string, minutos: number): string {
  const corpo = Buffer.from(JSON.stringify({ sub, exp: Math.floor(Date.now() / 1000) + minutos * 60 })).toString('base64url');
  return `eyJhbGciOiJub25lIn0.${corpo}.assinatura`;
}

describe('Tripo', () => {
  const item = {
    itemId: 'abc',
    title: 'treasure chest 3d model',
    cover: [{ url: 'https://tripo-data-public.rg1.data.tripo3d.com/x.webp' }],
    category: 'props',
    style: 'stylized',
    tags: ['chest'],
    author: { nickName: 'fulano' },
    bizInfo: { caption: 'a wooden chest' },
    isNsfw: false,
  };

  it('busca com o token renovado pela sessão e traduz o item', async () => {
    const { http, chamadas } = falso([
      [/whoami/, () => ({ tokenized: jwt('uid-1', 15) })],
      [/msapi/, () => ({ items: [item, { ...item, itemId: 'nsfw', isNsfw: true }], nextPageToken: '' })],
    ]);
    const ctx = contexto(http, { tripo: { sessao: 'sessao-a', dispositivo: 'dev' } });
    const r = await tripo.buscar('chest', { limite: 10 }, ctx);
    expect(r).toHaveLength(1);
    expect(r[0]).toMatchObject({
      ref: 'tripo:abc',
      nome: 'treasure chest 3d model',
      pagina: 'https://studio.tripo3d.ai/3d-model/abc',
      autor: 'fulano',
      custo: { creditos: 5 },
      licenca: { comercial: 'ver' },
    });
    const busca = chamadas.find((c) => /msapi/.test(c.url))!;
    expect(busca.p?.cabecalhos?.['x-uid']).toBe('uid-1');
    expect(busca.p?.cabecalhos?.['x-micro-method']).toBe('/tripo.community.api.search.SearchService/SearchItems');
  });

  it('quando o site recusa (401), renova o token uma vez e repete', async () => {
    let tentativas = 0;
    let renovacoes = 0;
    const { http } = falso([
      [/whoami/, () => (renovacoes++, { tokenized: jwt('uid-2', 15) })],
      [
        /msapi/,
        (url) => {
          if (tentativas++ === 0) throw new ErroHttp(401, url, 'token expirado');
          return { items: [item], nextPageToken: '' };
        },
      ],
    ]);
    const r = await tripo.buscar('chest', { limite: 5 }, contexto(http, { tripo: { sessao: 'sessao-b', dispositivo: 'dev' } }));
    expect(r).toHaveLength(1);
    expect(tentativas).toBe(2);
    expect(renovacoes).toBe(2);
  });

  it('403 de limite de tarefas não repete a exportação paga e vira mensagem clara', async () => {
    let exportacoes = 0;
    const { http } = falso([
      [/whoami/, () => ({ tokenized: jwt('uid-4', 15) })],
      [/project\/detail/, () => ({ code: 0, data: { project_name: 'Sword' } })],
      [
        /export-public-model/,
        (url) => {
          exportacoes++;
          throw new ErroHttp(403, url, '{"code":6105,"message":"You have reached your task parallel limitation"}');
        },
      ],
    ]);
    const ctx = contexto(http, { tripo: { sessao: 'sessao-d', dispositivo: 'dev' } });
    await expect(tripo.baixar('abc', { pasta: path.join(ctx.cfg.raiz, 'x') }, ctx)).rejects.toThrow(/limite de tarefas ao mesmo tempo/);
    expect(exportacoes).toBe(1);
  });

  it('sem sessão, fica desligado com o motivo', () => {
    expect(tripo.pronto(contexto(falso([]).http))).toMatchObject({ busca: false, download: false });
  });

  it('saldo lê a carteira e a cota', async () => {
    const { http } = falso([
      [/whoami/, () => ({ tokenized: jwt('uid-3', 15) })],
      [/profile\/payment/, () => ({ code: 0, data: { wallet: { total_credit: 785 } } })],
      [/export-limit/, () => ({ code: 0, data: { export_limit: { used_count: 5, total_count: 45, expire_at: '2026-11-01' } } })],
    ]);
    const s = await tripo.saldo!(contexto(http, { tripo: { sessao: 'sessao-c', dispositivo: 'dev' } }));
    expect(s).toEqual({ creditos: 785, unidade: 'créditos do Tripo', cota: { usada: 5, total: 45, vence: '2026-11-01' } });
  });
});

describe('Sketchfab', () => {
  const modelo = {
    uid: 'u1',
    name: 'Chest',
    viewerUrl: 'https://sketchfab.com/3d-models/chest-u1',
    thumbnails: { images: [{ width: 64, url: 'https://x/64.jpg' }, { width: 256, url: 'https://x/256.jpg' }, { width: 1024, url: 'https://x/1024.jpg' }] },
    user: { displayName: 'Autor' },
    license: { label: 'CC Attribution-NonCommercial' },
    archives: { glb: {}, gltf: {}, source: {} },
    faceCount: 1200,
    animationCount: 1,
    tags: [{ name: 'chest' }],
    categories: [{ name: 'Furniture' }],
  };

  it('traduz licença, foto de 256, triângulos e animação', async () => {
    const { http } = falso([[/\/v3\/search/, () => ({ results: [modelo], next: null })]]);
    const [a] = await sketchfab.buscar('chest', { limite: 5 }, contexto(http));
    expect(a).toMatchObject({
      ref: 'sketchfab:u1',
      miniatura: 'https://x/256.jpg',
      triangulos: 1200,
      animado: true,
      formatos: ['glb', 'gltf'],
      licenca: { codigo: 'CC-BY-NC', comercial: 'nao' },
    });
  });

  it('baixa com o token no cabeçalho "Token"', async () => {
    const { http, chamadas } = falso([
      [/\/download$/, () => ({ glb: { url: 'https://arquivos.sketchfab/m.glb' } })],
      [/\/models\/u1$/, () => modelo],
      [/arquivos\.sketchfab/, () => 'glTF'],
    ]);
    expect(sketchfab.pronto(contexto(http))).toMatchObject({ busca: true, download: false });
    const ctx = contexto(http, { sketchfab: { token: 'abc123' } });
    expect(sketchfab.pronto(ctx).download).toBe(true);
    const r = await sketchfab.baixar('u1', { pasta: path.join(ctx.cfg.raiz, 'd') }, ctx);
    expect(r.arquivos[0]).toMatch(/Chest\.glb$/);
    expect(chamadas.find((c) => /\/download$/.test(c.url))?.p?.cabecalhos?.Authorization).toBe('Token abc123');
  });
});

describe('Poly Haven', () => {
  it('filtra o catálogo pelas palavras e traz autor e triângulos', async () => {
    const { http } = falso([
      [
        /assets\?t=models/,
        () => ({
          Barrel_01: { name: 'Barrel 01', tags: ['metal'], categories: ['props'], authors: { 'Kirill Sannikov': 'All' }, polycount: 5626, thumbnail_url: 'https://cdn/b.png' },
          ArmChair_01: { name: 'Arm Chair 01', tags: ['seat'], categories: ['furniture'] },
        }),
      ],
    ]);
    const r = await polyhaven.buscar('barrel', { tipo: 'modelo', limite: 5 }, contexto(http));
    expect(r.map((a) => a.ref)).toEqual(['polyhaven:Barrel_01']);
    expect(r[0]).toMatchObject({ autor: 'Kirill Sannikov', triangulos: 5626, licenca: { codigo: 'CC0' } });
  });

  it('baixa o glTF e as texturas dentro da pasta, nunca fora', async () => {
    const { http, chamadas } = falso([
      [/\/info\//, () => ({ type: 2 })],
      [
        /\/files\//,
        () => ({
          gltf: {
            '1k': {
              gltf: {
                url: 'https://dl/Barrel_01_1k.gltf',
                include: { 'textures/a.jpg': { url: 'https://dl/a.jpg' }, '../../fora.txt': { url: 'https://dl/fora.txt' } },
              },
            },
          },
        }),
      ],
      [/https:\/\/dl\//, () => 'x'],
    ]);
    const ctx = contexto(http);
    const pasta = path.join(ctx.cfg.raiz, 'b');
    const r = await polyhaven.baixar('Barrel_01', { resolucao: '1k', pasta }, ctx);
    expect(r.arquivos.map((f) => path.relative(pasta, f).replace(/\\/g, '/'))).toEqual(['Barrel_01_1k.gltf', 'textures/a.jpg']);
    expect(chamadas.some((c) => /fora\.txt/.test(c.url))).toBe(false);
  });
});

describe('ambientCG, Gazebo Fuel, Poly Pizza e NASA', () => {
  it('ambientCG: tipo, foto e variantes', async () => {
    const { http, chamadas } = falso([
      [
        /api\/v3\/assets/,
        () => ({ assets: [{ id: 'Planks037A', title: 'Planks 037 A', type: 'material', url: 'https://ambientcg.com/a/Planks037A', thumbnails: { '256-PNG': 'https://t/256.png' }, downloads: [{ attributes: '1K-JPG' }, { attributes: '2K-JPG' }] }] }),
      ],
    ]);
    const [a] = await ambientcg.buscar('planks', { tipo: 'material', limite: 5 }, contexto(http));
    expect(a).toMatchObject({ tipo: 'material', miniatura: 'https://t/256.png', formatos: ['1K-JPG', '2K-JPG'], licenca: { codigo: 'CC0' } });
    expect(chamadas[0].url).toContain('type=material');
  });

  it('Gazebo Fuel: foto com o endereço completo e licença do item', async () => {
    const { http } = falso([
      [/fuel\.gazebosim/, () => [{ name: 'Mug_A', owner: 'GoogleResearch', thumbnail_url: '/GoogleResearch/models/Mug_A/tip/files/thumbnails/1.png', license_name: 'Creative Commons Attribution 4.0 International', license_url: 'http://creativecommons.org/licenses/by/4.0/' }]],
    ]);
    const [a] = await gso.buscar('mug', { limite: 5 }, contexto(http));
    expect(a).toMatchObject({
      ref: 'gso:GoogleResearch/Mug_A',
      nome: 'Mug A',
      miniatura: 'https://fuel.gazebosim.org/1.0/GoogleResearch/models/Mug_A/tip/files/thumbnails/1.png',
      licenca: { codigo: 'CC-BY', comercial: 'sim', credito: true },
    });
  });

  it('Poly Pizza: sem chave funciona pelo site; com chave usa a API, lê os campos e a licença "1" = CC0', async () => {
    expect(polypizza.pronto(contexto(falso([]).http))).toMatchObject({ busca: true, download: true });
    const { http, chamadas } = falso([
      [/api\.poly\.pizza\/v1\.1\/search/, () => ({ total: 1, results: [{ ID: 'p1', Title: 'Tree', Creator: { Username: 'Kenney' }, Licence: '1', 'Tri Count': 340, Thumbnail: 'https://static.poly.pizza/t.webp', Download: 'https://static.poly.pizza/p1.glb' }] })],
    ]);
    const ctx = contexto(http, { polypizza: { chave: 'k' } });
    const [a] = await polypizza.buscar('tree', { limite: 5 }, ctx);
    expect(a).toMatchObject({ ref: 'polypizza:p1', autor: 'Kenney', triangulos: 340, licenca: { codigo: 'CC0' } });
    expect(chamadas[0].p?.cabecalhos?.['X-Auth-Token']).toBe('k');
  });

  it('NASA: acha pelo caminho e usa a imagem da pasta como foto', async () => {
    const { http } = falso([
      [
        /git\/trees/,
        () => ({
          tree: [
            { path: '3D Models/Apollo LM/Apollo LM.glb', type: 'blob', size: 10 },
            { path: '3D Models/Apollo LM/Apollo LM.png', type: 'blob', size: 5 },
            { path: '3D Models/Mars Rover/rover.obj', type: 'blob', size: 10 },
          ],
        }),
      ],
    ]);
    const r = await nasa.buscar('apollo', { limite: 5 }, contexto(http));
    expect(r.map((a) => a.ref)).toEqual(['nasa:3D Models/Apollo LM/Apollo LM.glb']);
    expect(r[0].miniatura).toBe('https://raw.githubusercontent.com/nasa/NASA-3D-Resources/master/3D%20Models/Apollo%20LM/Apollo%20LM.png');
  });
});
