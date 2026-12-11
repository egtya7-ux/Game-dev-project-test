import fs from 'node:fs';
import path from 'node:path';
import { nomeSeguro } from './http';
import { textoDeCredito } from './licenca';
import type { Memoria } from './memoria';
import type { Achado, Conector, Contexto, Custo, Saldo } from './tipos';

// A trava de custo mora aqui, no código, e não na instrução da IA: no teste de 29/10/2026 o agente do
// reverse-api-engineer recebeu "no máximo 1 exportação", fez 3 e disse que não gastou nada.
// Regras: (1) download pago só sai com aceitar_custo = true, que o agente passa depois do ok do usuário;
// (2) o gasto do dia somado não passa de limiteCreditosPorDia; (3) o saldo é lido antes e depois e o gasto
// registrado é o medido, não o estimado.

export interface PedidoDownload {
  ref: string;
  formato?: string;
  resolucao?: string;
  pasta?: string;
  aceitarCusto?: boolean;
}

export type RespostaDownload =
  | {
      baixado: false;
      precisaOk: true;
      ref: string;
      nome?: string;
      custo: Custo;
      saldo?: Saldo | null;
      gastoHoje: number;
      limiteDoDia: number;
      mensagem: string;
    }
  | { baixado: false; recusado: true; ref: string; motivo: string; custo?: Custo; gastoHoje?: number; limiteDoDia?: number }
  | { baixado: false; parcial: true; ref: string; pasta: string; vieram: number; faltam: number; total: number; mensagem: string }
  | {
      baixado: true;
      ref: string;
      nome?: string;
      arquivos: string[];
      licenca: Achado['licenca'] | undefined;
      arquivoDeLicenca?: string;
      custo: Custo;
      gastoMedido?: number;
      saldoAntes?: number;
      saldoDepois?: number;
      nota?: string;
    };

export function separarRef(ref: string): { fonte: string; id: string } {
  const i = ref.indexOf(':');
  if (i <= 0) throw new Error(`ref inválida: "${ref}" (o formato é fonte:id, como vem do assethub_buscar)`);
  return { fonte: ref.slice(0, i), id: ref.slice(i + 1) };
}

export async function baixar(
  conectores: Conector[],
  pedido: PedidoDownload,
  ctx: Contexto,
  memoria: Memoria,
): Promise<RespostaDownload> {
  const { fonte, id } = separarRef(pedido.ref);
  const c = conectores.find((x) => x.nome === fonte);
  if (!c) return { baixado: false, recusado: true, ref: pedido.ref, motivo: `não conheço a fonte "${fonte}"` };
  const pronto = c.pronto(ctx);
  if (!pronto.download) return { baixado: false, recusado: true, ref: pedido.ref, motivo: pronto.motivo ?? 'download desligado nesta fonte' };

  const achado = memoria.achado(pedido.ref);
  const custo: Custo = c.custo ? await c.custo(id, ctx) : { creditos: 0 };
  const limite = ctx.cfg.limiteCreditosPorDia;
  const gastoHoje = memoria.gastoDoDia();

  let saldoAntes: Saldo | null = null;
  if (custo.creditos > 0) {
    saldoAntes = c.saldo ? await c.saldo(ctx).catch(() => null) : null;
    if (!pedido.aceitarCusto) {
      return {
        baixado: false,
        precisaOk: true,
        ref: pedido.ref,
        nome: achado?.nome,
        custo,
        saldo: saldoAntes,
        gastoHoje,
        limiteDoDia: limite,
        mensagem: `Este download custa ${custo.creditos} ${custo.unidade ?? 'créditos'}. Mostre o custo e o saldo ao usuário e só chame de novo com aceitar_custo: true depois do ok dele.`,
      };
    }
    if (gastoHoje + custo.creditos > limite) {
      return {
        baixado: false,
        recusado: true,
        ref: pedido.ref,
        motivo: `passaria do limite do dia (${gastoHoje} + ${custo.creditos} > ${limite}); para gastar mais, suba limite_creditos_por_dia no config.local.json`,
        custo,
        gastoHoje,
        limiteDoDia: limite,
      };
    }
    if (saldoAntes && Number.isFinite(saldoAntes.creditos) && saldoAntes.creditos < custo.creditos) {
      return { baixado: false, recusado: true, ref: pedido.ref, motivo: `saldo insuficiente: ${saldoAntes.creditos} ${saldoAntes.unidade}`, custo };
    }
  }

  // Pasta pelo fim do id, sem extensão: "3D Models/Apollo Lunar Module/x.glb" vira "x", "GoogleResearch/Mug" vira "Mug".
  const base = id.split('/').filter(Boolean).pop()!.replace(/\.[a-z0-9]{2,5}$/i, '');
  const pasta = pedido.pasta || path.join(ctx.cfg.pastaDownloads, fonte, nomeSeguro(base, 'item'));
  fs.mkdirSync(pasta, { recursive: true });
  let r;
  try {
    r = await c.baixar(id, { formato: pedido.formato, resolucao: pedido.resolucao, pasta }, ctx);
  } catch (e: any) {
    // Download pago que falhou: mede o saldo de novo e registra se cobrou mesmo assim, para o gasto do dia não mentir.
    if (custo.creditos > 0 && c.saldo && saldoAntes && Number.isFinite(saldoAntes.creditos)) {
      const depois = await c.saldo(ctx).catch(() => null);
      const gasto = depois && Number.isFinite(depois.creditos) ? saldoAntes.creditos - depois.creditos : undefined;
      if (gasto && gasto > 0) {
        memoria.gravarDownload({ ref: pedido.ref, arquivos: [], creditos: gasto, unidade: custo.unidade, saldoAntes: saldoAntes.creditos, saldoDepois: depois!.creditos, nota: `falhou: ${String(e?.message ?? e).slice(0, 200)}` });
      }
      throw new Error(
        `${String(e?.message ?? e)} (saldo antes ${saldoAntes.creditos}, depois ${depois?.creditos ?? '?'}; o saldo pode mudar por outra coisa rodando na conta)`,
      );
    }
    throw e;
  }

  // Download em várias chamadas (só fontes grátis fazem isso): devolve o progresso sem dar como baixado.
  if (r.incompleto) {
    return {
      baixado: false,
      parcial: true,
      ref: pedido.ref,
      pasta,
      vieram: r.incompleto.total - r.incompleto.faltam.length,
      faltam: r.incompleto.faltam.length,
      total: r.incompleto.total,
      mensagem: `Baixou ${r.incompleto.total - r.incompleto.faltam.length} de ${r.incompleto.total} arquivos (${r.incompleto.motivo}). Chame assethub_baixar de novo com a mesma ref e a mesma pasta ("${pasta}") para continuar de onde parou.`,
    };
  }

  let saldoDepois: Saldo | null = null;
  let gastoMedido: number | undefined;
  if (custo.creditos > 0) {
    saldoDepois = c.saldo ? await c.saldo(ctx).catch(() => null) : null;
    if (saldoAntes && saldoDepois && Number.isFinite(saldoAntes.creditos) && Number.isFinite(saldoDepois.creditos)) {
      gastoMedido = saldoAntes.creditos - saldoDepois.creditos;
    }
  }

  // A licença lida no próprio download (ex.: License.txt do pacote) vale mais que a da busca.
  const licenca = r.licenca ?? achado?.licenca;
  let arquivoDeLicenca: string | undefined;
  if (licenca) {
    arquivoDeLicenca = path.join(pasta, 'LICENCA.txt');
    fs.writeFileSync(arquivoDeLicenca, textoDeCredito(achado?.nome ?? id, achado?.autor, c.titulo, achado?.pagina, licenca), 'utf8');
  }

  memoria.gravarDownload({
    ref: pedido.ref,
    arquivos: r.arquivos,
    creditos: gastoMedido ?? custo.creditos,
    unidade: custo.unidade,
    saldoAntes: saldoAntes?.creditos,
    saldoDepois: saldoDepois?.creditos,
    nota: r.nota,
  });

  return {
    baixado: true,
    ref: pedido.ref,
    nome: achado?.nome,
    arquivos: r.arquivos,
    licenca,
    arquivoDeLicenca,
    custo,
    gastoMedido,
    saldoAntes: saldoAntes?.creditos,
    saldoDepois: saldoDepois?.creditos,
    nota: r.nota,
  };
}
