import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { baixar } from '../src/baixar';
import { buscarEmTodos, pontuar } from '../src/busca';
import type { Config } from '../src/config';
import { lerHome, lerPaginaPacote, lerPastaDrive, lerUploadsItch } from '../src/conectores/quaternius';
import { lerBusca as lerBuscaPolyPizza, lerPaginaModelo } from '../src/conectores/polypizza';
import { lerPagina } from '../src/conectores/kenney';
import { htmlDaGaleria } from '../src/galeria';
import type { Http } from '../src/http';
import { lerLicenca } from '../src/licenca';
import { lembrar } from '../src/conectores/comum';
import { Memoria } from '../src/memoria';
import type { Achado, Conector, Contexto, Saldo } from '../src/tipos';

function cfg(extra: Partial<Config> = {}): Config {
  const raiz = fs.mkdtempSync(path.join(os.tmpdir(), 'assethub-'));
  return {
    raiz,
    pastaDownloads: path.join(raiz, 'downloads'),
    pastaGalerias: path.join(raiz, 'galerias'),
    banco: ':memory:',
    limiteCreditosPorDia: 25,
    tripo: { sessao: '', dispositivo: 'x' },
    sketchfab: { token: '' },
    polypizza: { chave: '' },
    smithsonian: { chave: 'DEMO_KEY' },
    ...extra,
  };
}

const httpFalso: Http = {
  json: async () => ({}),
  texto: async () => '',
  arquivo: async (_u, destino) => {
    fs.mkdirSync(path.dirname(destino), { recursive: true });
    fs.writeFileSync(destino, 'x');
    return 1;
  },
};

function achado(fonte: string, id: string, nome: string, extra: Partial<Achado> = {}): Achado {
  return {
    ref: `${fonte}:${id}`,
    fonte,
    id,
    nome,
    tipo: 'modelo',
    licenca: { codigo: 'CC0', comercial: 'sim', credito: false },
    custo: { creditos: 0 },
    ...extra,
  };
}

function conectorFalso(nome: string, achados: Achado[], extra: Partial<Conector> = {}): Conector {
  return {
    nome,
    titulo: nome,
    site: 'https://exemplo',
    tipos: ['modelo'],
    licencaTipica: 'CC0',
    pronto: () => ({ busca: true, download: true }),
    buscar: async () => achados.map((a) => ({ ...a })),
    baixar: async (id, { pasta }) => {
      const f = path.join(pasta, `${id}.glb`);
      fs.mkdirSync(pasta, { recursive: true });
      fs.writeFileSync(f, 'glTF');
      return { arquivos: [f] };
    },
    ...extra,
  };
}

describe('licença', () => {
  it('lê os rótulos do Sketchfab, do Fuel e do Poly Pizza', () => {
    expect(lerLicenca('CC Attribution')).toMatchObject({ codigo: 'CC-BY', comercial: 'sim', credito: true });
    expect(lerLicenca('CC Attribution-NonCommercial')).toMatchObject({ codigo: 'CC-BY-NC', comercial: 'nao' });
    expect(lerLicenca('CC Attribution-NonCommercial-NoDerivs')).toMatchObject({ codigo: 'CC-BY-NC-ND', comercial: 'nao', semModificar: true });
    expect(lerLicenca('CC Attribution-ShareAlike')).toMatchObject({ codigo: 'CC-BY-SA', comercial: 'sim', mesmaLicenca: true });
    expect(lerLicenca('CC0 Public Domain')).toMatchObject({ codigo: 'CC0', comercial: 'sim', credito: false });
    expect(lerLicenca('Creative Commons Attribution 4.0 International')).toMatchObject({ codigo: 'CC-BY', comercial: 'sim' });
    expect(lerLicenca('Free Standard')).toMatchObject({ comercial: 'ver' });
    expect(lerLicenca('Editorial')).toMatchObject({ comercial: 'nao' });
    expect(lerLicenca('')).toMatchObject({ codigo: 'desconhecida', comercial: 'ver' });
  });
});

describe('busca em todos', () => {
  const ctx: Contexto = { cfg: cfg(), http: httpFalso };

  it('intercala os sites, põe antes quem tem a palavra no nome e não cai quando um site falha', async () => {
    const a = conectorFalso('a', [achado('a', '1', 'Red Dragon'), achado('a', '2', 'Dragon Egg'), achado('a', '3', 'Soda', { tags: ['dragon fruit'] })]);
    const b = conectorFalso('b', [achado('b', '1', 'Big Dragon')]);
    const quebrado = conectorFalso('c', [], { buscar: async () => Promise.reject(new Error('caiu')) });
    const r = await buscarEmTodos([a, b, quebrado], { consulta: 'dragon' }, ctx);
    expect(r.achados.map((x) => x.ref)).toEqual(['a:1', 'b:1', 'a:2', 'a:3']);
    expect(r.fontes.find((f) => f.fonte === 'c')).toMatchObject({ ok: false, erro: 'caiu' });
  });

  it('filtra por licença e conta o que tirou', async () => {
    const a = conectorFalso('a', [
      achado('a', '1', 'Dragon'),
      achado('a', '2', 'Dragon NC', { licenca: { codigo: 'CC-BY-NC', comercial: 'nao', credito: true } }),
      achado('a', '3', 'Dragon BY', { licenca: { codigo: 'CC-BY', comercial: 'sim', credito: true } }),
    ]);
    const comercial = await buscarEmTodos([a], { consulta: 'dragon', uso: 'comercial' }, ctx);
    expect(comercial.achados.map((x) => x.id)).toEqual(['1', '3']);
    expect(comercial.removidosPelaLicenca).toBe(1);
    const cc0 = await buscarEmTodos([a], { consulta: 'dragon', uso: 'cc0' }, ctx);
    expect(cc0.achados.map((x) => x.id)).toEqual(['1']);
  });

  it('pacote conta como modelo, e o site sem o tipo é pulado', async () => {
    const pacotes = conectorFalso('k', [achado('k', 'kit', 'Castle Kit', { tipo: 'pack' })], { tipos: ['pack', 'modelo'] });
    const so_material = conectorFalso('m', [achado('m', 'w', 'Wood', { tipo: 'material' })], { tipos: ['material'] });
    const r = await buscarEmTodos([pacotes, so_material], { consulta: 'castle', tipo: 'modelo' }, ctx);
    expect(r.achados.map((x) => x.ref)).toEqual(['k:kit']);
    expect(r.fontes.find((f) => f.fonte === 'm')?.pulada).toMatch(/não tem modelo/);
  });

  it('pontua nome acima de tag, sem acento e sem maiúscula', () => {
    expect(pontuar(achado('a', '1', 'Dragão Vermelho'), 'dragao')).toBeGreaterThan(pontuar(achado('a', '2', 'Ovo', { tags: ['dragao'] }), 'dragao'));
  });
});

describe('trava de custo', () => {
  function pago(saldos: number[]) {
    let i = 0;
    return conectorFalso('pago', [], {
      custo: async () => ({ creditos: 5, unidade: 'créditos' }),
      saldo: async (): Promise<Saldo> => ({ creditos: saldos[Math.min(i++, saldos.length - 1)], unidade: 'créditos' }),
    });
  }

  it('sem aceitar_custo não baixa e devolve o custo e o saldo', async () => {
    const memoria = new Memoria(':memory:');
    const c = pago([100]);
    let chamou = false;
    c.baixar = async () => {
      chamou = true;
      return { arquivos: [] };
    };
    const r = await baixar([c], { ref: 'pago:x' }, { cfg: cfg(), http: httpFalso }, memoria);
    expect(r).toMatchObject({ baixado: false, precisaOk: true, custo: { creditos: 5 }, saldo: { creditos: 100 } });
    expect(chamou).toBe(false);
    expect(memoria.gastoDoDia()).toBe(0);
  });

  it('com aceitar_custo baixa e registra o gasto medido pelo saldo, não o estimado', async () => {
    const memoria = new Memoria(':memory:');
    const r = await baixar([pago([100, 95])], { ref: 'pago:x', aceitarCusto: true }, { cfg: cfg(), http: httpFalso }, memoria);
    expect(r).toMatchObject({ baixado: true, gastoMedido: 5, saldoAntes: 100, saldoDepois: 95 });
    expect(memoria.gastoDoDia()).toBe(5);
  });

  it('download pago que falha: mede o saldo de novo e registra se cobrou', async () => {
    const memoria = new Memoria(':memory:');
    const c = pago([100, 95]);
    c.baixar = async () => {
      throw new Error('o site caiu no meio');
    };
    await expect(baixar([c], { ref: 'pago:x', aceitarCusto: true }, { cfg: cfg(), http: httpFalso }, memoria)).rejects.toThrow(/saldo antes 100, depois 95/);
    expect(memoria.gastoDoDia()).toBe(5);
  });

  it('download pago que falha sem cobrar não registra gasto', async () => {
    const memoria = new Memoria(':memory:');
    const c = pago([100, 100]);
    c.baixar = async () => {
      throw new Error('recusado');
    };
    await expect(baixar([c], { ref: 'pago:x', aceitarCusto: true }, { cfg: cfg(), http: httpFalso }, memoria)).rejects.toThrow(/recusado/);
    expect(memoria.gastoDoDia()).toBe(0);
  });

  it('download em partes devolve o progresso, sem dar como baixado e sem gravar licença', async () => {
    const memoria = new Memoria(':memory:');
    const c = conectorFalso('drive', [], {
      baixar: async () => ({ arquivos: ['a.gltf'], incompleto: { faltam: ['b.gltf', 'c.gltf'], total: 3, motivo: 'limite' } }),
    });
    const ctx = { cfg: cfg(), http: httpFalso };
    const r = await baixar([c], { ref: 'drive:pacote' }, ctx, memoria);
    expect(r).toMatchObject({ baixado: false, parcial: true, vieram: 1, faltam: 2, total: 3 });
    expect((r as any).mensagem).toMatch(/Chame assethub_baixar de novo/);
    expect(fs.existsSync(path.join((r as any).pasta, 'LICENCA.txt'))).toBe(false);
    expect(memoria.downloads()).toHaveLength(0);
  });

  it('recusa quando passaria do limite do dia', async () => {
    const memoria = new Memoria(':memory:');
    memoria.gravarDownload({ ref: 'pago:antes', arquivos: [], creditos: 22 });
    const r = await baixar([pago([100])], { ref: 'pago:x', aceitarCusto: true }, { cfg: cfg(), http: httpFalso }, memoria);
    expect(r).toMatchObject({ baixado: false, recusado: true });
    expect((r as any).motivo).toMatch(/limite do dia/);
  });

  it('download grátis grava o LICENCA.txt com o crédito', async () => {
    const memoria = new Memoria(':memory:');
    const a = achado('livre', 'mug', 'Mug', { autor: 'Fulano', pagina: 'https://exemplo/mug', licenca: { codigo: 'CC-BY', comercial: 'sim', credito: true } });
    memoria.gravarBusca('mug', {}, [a], []);
    const r = await baixar([conectorFalso('livre', [])], { ref: 'livre:mug' }, { cfg: cfg(), http: httpFalso }, memoria);
    expect(r.baixado).toBe(true);
    const txt = fs.readFileSync((r as any).arquivoDeLicenca, 'utf8');
    expect(txt).toMatch(/Crédito obrigatório: "Mug" por Fulano/);
  });
});

describe('lista guardada', () => {
  it('não guarda erro nem lista vazia, e guarda a lista cheia', async () => {
    let chamadas = 0;
    const respostas: (() => Promise<string[]>)[] = [async () => Promise.reject(new Error('caiu')), async () => [], async () => ['a'], async () => ['b']];
    const pegar = lembrar(1, () => respostas[chamadas++]());
    await expect(pegar()).rejects.toThrow('caiu');
    expect(await pegar()).toEqual([]);
    expect(await pegar()).toEqual(['a']);
    expect(await pegar()).toEqual(['a']);
    expect(chamadas).toBe(3);
  });
});

describe('memória', () => {
  it('acha no histórico com todas as palavras e conta as vezes', () => {
    const m = new Memoria(':memory:');
    m.gravarBusca('dragon', {}, [achado('a', '1', 'Red Dragon', { tags: ['low poly'] }), achado('a', '2', 'Blue Dragon')], []);
    m.gravarBusca('dragon', {}, [achado('a', '1', 'Red Dragon', { tags: ['low poly'] })], []);
    const r = m.historico('dragon low');
    expect(r.map((x) => x.ref)).toEqual(['a:1']);
    expect(r[0].vezes).toBe(2);
  });
});

describe('leitores de HTML', () => {
  it('Kenney: lê o cartão da lista', () => {
    const html = `<div class='asset'> <a href='https://kenney.nl/assets/castle-kit'> <div class='cover' style='background-image:url("https://kenney.nl/media/a/sample.png")'></div> </a> <h2><a href='https://kenney.nl/assets/castle-kit'>Castle Kit</a></h2> <span class='bold text-muted'><span><a href='https://kenney.nl/assets/category:3D'>3D</a></span></span> </div>`;
    expect(lerPagina(html)).toEqual([{ url: 'https://kenney.nl/assets/castle-kit', slug: 'castle-kit', capa: 'https://kenney.nl/media/a/sample.png', titulo: 'Castle Kit', categorias: ['3D'] }]);
  });

  it('itch.io: lê o arquivo nas duas ordens de atributo que o site usa', () => {
    const a = `<a href="javascript:void(0);" data-upload_id="18998851">Download</a><div class="info_column"><div class="upload_name"><strong class="name" title="Kit[Standard].zip">Kit[Standard].zip</strong> <span class="file_size"><span>45 MB</span></span>`;
    const b = a.replace('<strong class="name" title="Kit[Standard].zip">', '<strong title="Kit[Standard].zip" class="name">');
    for (const html of [a, b]) expect(lerUploadsItch(html)).toEqual([{ id: '18998851', nome: 'Kit[Standard].zip', tamanho: '45 MB' }]);
  });

  it('Quaternius: lê a página do pacote (Drive ou itch.io, e se diz CC0)', () => {
    expect(lerPaginaPacote(`<a href="https://creativecommons.org/publicdomain/zero/1.0/">CC0</a> window.open('https://drive.google.com/drive/folders/18m4Kpz?usp=sharing')`)).toMatchObject({
      drive: '18m4Kpz',
      licenca: { codigo: 'CC0' },
    });
    expect(lerPaginaPacote(`<a href="https://quaternius.itch.io/bestiary-dungeon-monsters-kit">`)).toMatchObject({
      itch: 'https://quaternius.itch.io/bestiary-dungeon-monsters-kit',
      licenca: { codigo: 'QAL-1.0' },
    });
  });

  it('Google Drive: lê a lista da pasta pública', () => {
    const html = `<a href="https://drive.google.com/drive/folders/PASTA1?usp=sharing" target="_blank"><div class="flip-entry-title">glTF</div></a><a href="https://drive.google.com/file/d/ARQ1/view?usp=drive_web"><div class="x"></div><div class="flip-entry-title">Alien.gltf</div></a>`;
    expect(lerPastaDrive(html)).toEqual([
      { id: 'PASTA1', nome: 'glTF', pasta: true },
      { id: 'ARQ1', nome: 'Alien.gltf', pasta: false },
    ]);
  });

  it('Poly Pizza sem chave: lê a busca e a página do modelo', () => {
    const busca = `<a href="/m/6Yjt8nIwLsD"><div class="MuiCardMedia-root" title="Tree" loading="lazy"><div><img src="https://static.poly.pizza/e1349d8c.webp" class="w-full"/></div></div></a><a href="/m/6Yjt8nIwLsD"><div class="MuiCardMedia-root" title="Tree"><img src="https://static.poly.pizza/e1349d8c.webp"/></div></a>`;
    expect(lerBuscaPolyPizza(busca)).toEqual([{ id: '6Yjt8nIwLsD', titulo: 'Tree', miniatura: 'https://static.poly.pizza/e1349d8c.webp' }]);
    const pagina = `<meta property="og:title" content="Tree - Free Model By Marc Solà"/><path d="M12 7.77L18.39 18H5.61L12 7.77M12 4L2 20h20L12 4z"></path></svg><span>41.3k</span> Jul 10, 2017 • OBJ /GLTF format • Creative Commons Attribution<a href="x"> https://static.poly.pizza/e1349d8c.glb"`;
    expect(lerPaginaModelo(pagina)).toMatchObject({ autor: 'Marc Solà', triangulos: 41300, licenca: { codigo: 'CC-BY' }, glb: 'https://static.poly.pizza/e1349d8c.glb' });
  });

  it('Quaternius: lê título, tags e as palavras escondidas', () => {
    const html = `<div class="pack"> <div class="hvr-sink"> <a href="/packs/downtowncitymegakit.html" ><img class="gallery-img" border="0" src="/assets/images/thumbnails/downtown.jpg" alt="" /></a> <div class="PackText">Downtown City MegaKit <!--TITLE --> <!--PUBLIC TAGS --> <div class="viewtag tags">Environment</div> <div class="viewtag tags">Modular</div> </div> <!--HIDDEN TAGS --> <noscript>modular city urban</noscript> </div>`;
    const [p] = lerHome(html);
    expect(p).toMatchObject({ slug: 'downtowncitymegakit', titulo: 'Downtown City MegaKit', tags: ['Environment', 'Modular'], palavras: 'modular city urban' });
  });
});

describe('galeria', () => {
  it('escapa o texto dos sites e só aceita https nas imagens', () => {
    const html = htmlDaGaleria('x', new Date().toISOString(), [achado('a', '1', '<script>alert(1)</script>', { miniatura: 'javascript:alert(1)' })], []);
    expect(html).not.toContain('<script>alert(1)</script>');
    expect(html).not.toContain('javascript:alert');
  });
});
