import fs from 'node:fs';
import path from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import type { Achado } from './tipos';

// Guarda cada busca, cada achado (uma linha por ref, atualizada quando aparece de novo) e cada download com o custo
// medido. Serve para "achar o que já vi" sem perguntar aos sites e para a trava de custo somar o gasto do dia.

export interface RegistroDownload {
  ref: string;
  arquivos: string[];
  creditos: number;
  unidade?: string;
  saldoAntes?: number;
  saldoDepois?: number;
  nota?: string;
}

export class Memoria {
  private db: DatabaseSync;

  constructor(arquivo: string) {
    if (arquivo !== ':memory:') fs.mkdirSync(path.dirname(arquivo), { recursive: true });
    this.db = new DatabaseSync(arquivo);
    this.db.exec(`
      PRAGMA journal_mode = WAL;
      PRAGMA busy_timeout = 5000;
      CREATE TABLE IF NOT EXISTS buscas (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        consulta TEXT NOT NULL,
        filtros TEXT NOT NULL,
        quando TEXT NOT NULL,
        total INTEGER NOT NULL,
        fontes TEXT NOT NULL
      );
      CREATE TABLE IF NOT EXISTS achados (
        ref TEXT PRIMARY KEY,
        fonte TEXT NOT NULL,
        nome TEXT NOT NULL,
        texto TEXT NOT NULL,
        licenca TEXT NOT NULL,
        comercial TEXT NOT NULL,
        json TEXT NOT NULL,
        primeira_vez TEXT NOT NULL,
        ultima_vez TEXT NOT NULL,
        vezes INTEGER NOT NULL DEFAULT 1
      );
      CREATE TABLE IF NOT EXISTS busca_achados (
        busca_id INTEGER NOT NULL,
        ref TEXT NOT NULL,
        posicao INTEGER NOT NULL,
        PRIMARY KEY (busca_id, ref)
      );
      CREATE TABLE IF NOT EXISTS downloads (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ref TEXT NOT NULL,
        quando TEXT NOT NULL,
        dia TEXT NOT NULL,
        arquivos TEXT NOT NULL,
        creditos REAL NOT NULL,
        unidade TEXT,
        saldo_antes REAL,
        saldo_depois REAL,
        nota TEXT
      );
    `);
  }

  gravarBusca(consulta: string, filtros: object, achados: Achado[], fontes: object): number {
    const agora = new Date().toISOString();
    const r = this.db
      .prepare('INSERT INTO buscas (consulta, filtros, quando, total, fontes) VALUES (?, ?, ?, ?, ?)')
      .run(consulta, JSON.stringify(filtros), agora, achados.length, JSON.stringify(fontes));
    const buscaId = Number(r.lastInsertRowid);
    const up = this.db.prepare(`
      INSERT INTO achados (ref, fonte, nome, texto, licenca, comercial, json, primeira_vez, ultima_vez)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(ref) DO UPDATE SET nome = excluded.nome, texto = excluded.texto, licenca = excluded.licenca,
        comercial = excluded.comercial, json = excluded.json, ultima_vez = excluded.ultima_vez, vezes = vezes + 1`);
    const liga = this.db.prepare('INSERT OR IGNORE INTO busca_achados (busca_id, ref, posicao) VALUES (?, ?, ?)');
    achados.forEach((a, i) => {
      const texto = [a.nome, a.autor, ...(a.tags ?? []), a.fonte, a.tipo].filter(Boolean).join(' ').toLowerCase();
      up.run(a.ref, a.fonte, a.nome, texto, a.licenca.codigo, a.licenca.comercial, JSON.stringify(a), agora, agora);
      liga.run(buscaId, a.ref, i);
    });
    return buscaId;
  }

  achadosDaBusca(buscaId: number): { consulta: string; quando: string; fontes: any; achados: Achado[] } | null {
    const b = this.db.prepare('SELECT consulta, quando, fontes FROM buscas WHERE id = ?').get(buscaId) as any;
    if (!b) return null;
    const linhas = this.db
      .prepare('SELECT a.json FROM busca_achados ba JOIN achados a ON a.ref = ba.ref WHERE ba.busca_id = ? ORDER BY ba.posicao')
      .all(buscaId) as any[];
    return { consulta: b.consulta, quando: b.quando, fontes: JSON.parse(b.fontes), achados: linhas.map((l) => JSON.parse(l.json)) };
  }

  ultimaBusca(): number | null {
    const r = this.db.prepare('SELECT id FROM buscas ORDER BY id DESC LIMIT 1').get() as any;
    return r ? Number(r.id) : null;
  }

  achado(ref: string): Achado | null {
    const r = this.db.prepare('SELECT json FROM achados WHERE ref = ?').get(ref) as any;
    return r ? JSON.parse(r.json) : null;
  }

  /** Procura no que já apareceu em buscas anteriores: todas as palavras precisam aparecer. */
  historico(consulta: string, opcoes: { fonte?: string; comercial?: boolean; limite?: number } = {}): (Achado & { vezes: number; ultima_vez: string })[] {
    const palavras = consulta.toLowerCase().split(/\s+/).filter(Boolean);
    const onde: string[] = [];
    const args: string[] = [];
    for (const p of palavras) {
      onde.push('texto LIKE ?');
      args.push(`%${p}%`);
    }
    if (opcoes.fonte) {
      onde.push('fonte = ?');
      args.push(opcoes.fonte);
    }
    if (opcoes.comercial) onde.push("comercial = 'sim'");
    const sql = `SELECT json, vezes, ultima_vez FROM achados ${onde.length ? 'WHERE ' + onde.join(' AND ') : ''}
      ORDER BY ultima_vez DESC LIMIT ${Math.max(1, Math.min(opcoes.limite ?? 50, 500))}`;
    return (this.db.prepare(sql).all(...args) as any[]).map((l) => ({ ...JSON.parse(l.json), vezes: l.vezes, ultima_vez: l.ultima_vez }));
  }

  gravarDownload(d: RegistroDownload): void {
    const agora = new Date();
    this.db
      .prepare(
        'INSERT INTO downloads (ref, quando, dia, arquivos, creditos, unidade, saldo_antes, saldo_depois, nota) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
      )
      .run(d.ref, agora.toISOString(), diaLocal(agora), JSON.stringify(d.arquivos), d.creditos, d.unidade ?? null, d.saldoAntes ?? null, d.saldoDepois ?? null, d.nota ?? null);
  }

  gastoDoDia(dia = diaLocal(new Date())): number {
    const r = this.db.prepare('SELECT COALESCE(SUM(creditos), 0) AS total FROM downloads WHERE dia = ?').get(dia) as any;
    return Number(r.total);
  }

  downloads(limite = 20): any[] {
    return (this.db.prepare('SELECT * FROM downloads ORDER BY id DESC LIMIT ?').all(limite) as any[]).map((d) => ({ ...d, arquivos: JSON.parse(d.arquivos) }));
  }

  fechar(): void {
    this.db.close();
  }
}

export function diaLocal(d: Date): string {
  const z = new Date(d.getTime() - d.getTimezoneOffset() * 60_000);
  return z.toISOString().slice(0, 10);
}
