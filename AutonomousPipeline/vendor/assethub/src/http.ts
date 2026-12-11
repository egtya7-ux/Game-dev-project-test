import fs from 'node:fs';
import path from 'node:path';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';

export const AGENTE = 'assethub/0.1 (+https://github.com/FFloriani/assethub)';

export class ErroHttp extends Error {
  constructor(
    public status: number,
    public url: string,
    public corpo: string,
  ) {
    super(`HTTP ${status} em ${url.split('?')[0]}: ${corpo.slice(0, 200)}`);
  }
}

/**
 * O site respondeu 200 com uma página HTML no lugar do arquivo (limite do Google Drive, desafio da Cloudflare…).
 * Em 29/10/2026 o Drive devolveu "Quota exceeded" em 31 de 57 arquivos, e elas foram salvas com nome de modelo.
 */
export class ErroPaginaNoLugar extends Error {
  constructor(
    public url: string,
    public titulo: string,
  ) {
    super(`o site devolveu uma página ("${titulo}") em vez do arquivo: ${url.split('?')[0]}`);
  }
}

export interface PedidoHttp {
  metodo?: string;
  cabecalhos?: Record<string, string>;
  json?: unknown;
  /** Milissegundos. */
  tempo?: number;
}

/** fetch com tempo-limite, User-Agent e erro legível. Os conectores usam só isto, para os testes trocarem por um falso. */
export interface Http {
  json<T = any>(url: string, pedido?: PedidoHttp): Promise<T>;
  texto(url: string, pedido?: PedidoHttp): Promise<string>;
  /** Baixa para o arquivo e devolve o tamanho em bytes. */
  arquivo(url: string, destino: string, pedido?: PedidoHttp): Promise<number>;
  /** A resposta crua, sem seguir redirecionamento e sem erro por status: para fluxos com cookie (itch.io). */
  bruto?(url: string, pedido?: PedidoHttp & { corpo?: string }): Promise<Response>;
}

async function chamar(url: string, p: PedidoHttp = {}): Promise<Response> {
  const cab: Record<string, string> = { 'User-Agent': AGENTE, ...(p.cabecalhos ?? {}) };
  let corpo: string | undefined;
  if (p.json !== undefined) {
    corpo = JSON.stringify(p.json);
    cab['Content-Type'] = cab['Content-Type'] ?? 'application/json';
  }
  const resp = await fetch(url, {
    method: p.metodo ?? (corpo ? 'POST' : 'GET'),
    headers: cab,
    body: corpo,
    redirect: 'follow',
    signal: AbortSignal.timeout(p.tempo ?? 30_000),
  });
  if (!resp.ok) throw new ErroHttp(resp.status, url, await resp.text().catch(() => ''));
  return resp;
}

export const httpReal: Http = {
  async json(url, p) {
    return (await chamar(url, p)).json();
  },
  async texto(url, p) {
    return (await chamar(url, p)).text();
  },
  async arquivo(url, destino, p) {
    const resp = await chamar(url, { tempo: 600_000, ...p });
    if (/text\/html/i.test(resp.headers.get('content-type') ?? '') && !/\.html?$/i.test(destino)) {
      const html = await resp.text().catch(() => '');
      throw new ErroPaginaNoLugar(url, /<title>([^<]*)<\/title>/i.exec(html)?.[1]?.trim() || 'página sem título');
    }
    fs.mkdirSync(path.dirname(destino), { recursive: true });
    const tmp = destino + '.parcial';
    await pipeline(Readable.fromWeb(resp.body as any), fs.createWriteStream(tmp));
    fs.renameSync(tmp, destino);
    return fs.statSync(destino).size;
  },
  async bruto(url, p = {}) {
    return fetch(url, {
      method: p.metodo ?? (p.corpo !== undefined ? 'POST' : 'GET'),
      headers: { 'User-Agent': AGENTE, ...(p.cabecalhos ?? {}) },
      body: p.corpo,
      redirect: 'manual',
      signal: AbortSignal.timeout(p.tempo ?? 30_000),
    });
  },
};

/** Nome de arquivo seguro no Windows. */
export function nomeSeguro(nome: string, padrao = 'arquivo'): string {
  const limpo = nome
    .replace(/[\\/:*?"<>|\x00-\x1f]+/g, '_')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/[. ]+$/, '');
  return limpo.slice(0, 120) || padrao;
}

export function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') u.set(k, String(v));
  const s = u.toString();
  return s ? '?' + s : '';
}
