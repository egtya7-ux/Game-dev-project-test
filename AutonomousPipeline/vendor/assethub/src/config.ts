import fs from 'node:fs';
import path from 'node:path';

export interface Config {
  raiz: string;
  pastaDownloads: string;
  pastaGalerias: string;
  banco: string;
  /** Teto de créditos pagos por dia, somado entre as fontes. A trava do download respeita isso no código. */
  limiteCreditosPorDia: number;
  tripo: { sessao: string; dispositivo: string; sessaoVence?: string };
  sketchfab: { token: string };
  polypizza: { chave: string };
  smithsonian: { chave: string };
}

/** A pasta do AssetHub: a que tem o package.json, acima de dist/ ou src/. */
export function raizDoAssetHub(): string {
  return path.resolve(__dirname, '..');
}

function texto(v: unknown, padrao = ''): string {
  return typeof v === 'string' ? v.trim() : padrao;
}

export function lerConfig(raiz = raizDoAssetHub()): Config {
  const arquivo = process.env.ASSETHUB_CONFIG || path.join(raiz, 'config.local.json');
  let bruto: Record<string, any> = {};
  if (fs.existsSync(arquivo)) {
    bruto = JSON.parse(fs.readFileSync(arquivo, 'utf8').replace(/^﻿/, ''));
  }
  const env = process.env;
  return {
    raiz,
    pastaDownloads: texto(env.ASSETHUB_DOWNLOADS) || texto(bruto.pasta_downloads) || path.join(raiz, 'downloads'),
    pastaGalerias: texto(bruto.pasta_galerias) || path.join(raiz, 'galerias'),
    banco: texto(env.ASSETHUB_BANCO) || path.join(raiz, 'dados', 'assethub.db'),
    limiteCreditosPorDia: Number(bruto.limite_creditos_por_dia ?? 25),
    tripo: {
      sessao: texto(env.TRIPO_SESSION) || texto(bruto.tripo?.sessao),
      dispositivo: texto(bruto.tripo?.dispositivo) || 'assethub00000000000000000000000000',
      sessaoVence: texto(bruto.tripo?.sessao_vence) || undefined,
    },
    sketchfab: { token: texto(env.SKETCHFAB_API_TOKEN) || texto(bruto.sketchfab?.token) },
    polypizza: { chave: texto(env.POLY_PIZZA_API_KEY) || texto(bruto.polypizza?.chave) },
    smithsonian: { chave: texto(env.SMITHSONIAN_API_KEY) || texto(bruto.smithsonian?.chave) || 'DEMO_KEY' },
  };
}
