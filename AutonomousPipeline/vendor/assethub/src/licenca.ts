import type { Licenca } from './tipos';

// Regras de licença para jogo (levantadas numa pesquisa de sites de assets em 28/10/2026):
// NC proíbe jogo comercial (anúncio e compra no jogo contam); ND proíbe modificar (retopo, retextura, rig);
// BY exige crédito; SA obriga o derivado a ter a mesma licença; editorial não serve para jogo.

export function lerLicenca(original: string | undefined | null, url?: string): Licenca {
  const bruto = (original ?? '').trim();
  const s = bruto.toLowerCase().replace(/[_\s]+/g, '-');
  const base = (l: Omit<Licenca, 'original' | 'url'>): Licenca => ({ ...l, original: bruto || undefined, url });

  if (!s) return base({ codigo: 'desconhecida', comercial: 'ver', credito: false, aviso: 'o site não informou a licença' });
  if (/cc0|public-?domain|cc-?zero|domínio-público|dominio-publico/.test(s))
    return base({ codigo: 'CC0', comercial: 'sim', credito: false });
  if (/editorial/.test(s))
    return base({ codigo: 'editorial', comercial: 'nao', credito: true, aviso: 'editorial não serve para jogo' });

  const cc = /(^|[^a-z])(cc|creative-?commons)|attribution|^by(-|$)/.test(s);
  if (cc) {
    const nc = /(^|-)nc(-|$)|non-?commercial|noncommercial/.test(s);
    const nd = /(^|-)nd(-|$)|no-?deriv/.test(s);
    const sa = /(^|-)sa(-|$)|share-?alike/.test(s);
    const codigo = ['CC-BY', nc && 'NC', nd && 'ND', sa && 'SA'].filter(Boolean).join('-');
    const avisos = [nc && 'não comercial', nd && 'não pode modificar', sa && 'derivado com a mesma licença'].filter(Boolean);
    return base({
      codigo,
      comercial: nc ? 'nao' : 'sim',
      credito: true,
      mesmaLicenca: sa || undefined,
      semModificar: nd || undefined,
      aviso: avisos.length ? avisos.join('; ') : 'dar crédito ao autor',
    });
  }
  if (/royalty-?free|standard|commercial-?use|free-?for-?commercial/.test(s))
    return base({ codigo: 'royalty-free', comercial: 'ver', credito: false, aviso: 'licença da loja: leia os termos' });
  if (/all-?rights-?reserved|personal|non-?commercial/.test(s))
    return base({ codigo: 'restrita', comercial: 'nao', credito: true, aviso: 'uso pessoal ou todos os direitos reservados' });
  return base({ codigo: 'outra', comercial: 'ver', credito: false, aviso: 'leia a licença no site' });
}

export const CC0: Licenca = { codigo: 'CC0', comercial: 'sim', credito: false };

/** Texto de crédito para um arquivo LICENCA.txt ao lado do download. */
export function textoDeCredito(nome: string, autor: string | undefined, fonte: string, pagina: string | undefined, l: Licenca): string {
  const linhas = [
    `Modelo: ${nome}`,
    autor ? `Autor: ${autor}` : undefined,
    `Fonte: ${fonte}${pagina ? ` — ${pagina}` : ''}`,
    `Licença: ${l.codigo}${l.original && l.original !== l.codigo ? ` (${l.original})` : ''}`,
    `Uso comercial: ${l.comercial === 'sim' ? 'sim' : l.comercial === 'nao' ? 'não' : 'confira os termos'}`,
    l.credito ? `Crédito obrigatório: "${nome}"${autor ? ` por ${autor}` : ''}, ${fonte}, ${l.codigo}${pagina ? `, ${pagina}` : ''}` : undefined,
    l.aviso ? `Atenção: ${l.aviso}` : undefined,
    l.url ? `Termos: ${l.url}` : undefined,
    `Baixado pelo AssetHub em ${new Date().toISOString().slice(0, 10)}.`,
  ];
  return linhas.filter(Boolean).join('\n') + '\n';
}
