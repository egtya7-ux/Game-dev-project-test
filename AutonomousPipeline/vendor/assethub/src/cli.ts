#!/usr/bin/env node
import { abrirAssetHub, baixarRef, buscar, fontes, gastos, historico } from './assethub';

// Uso no terminal, para testar sem o Claude:
//   assethub buscar "dragon" [--tipo modelo] [--uso comercial] [--fontes polyhaven,sketchfab]
//   assethub fontes
//   assethub historico "dragon"
//   assethub baixar polyhaven:ArmChair_01 [--formato gltf] [--aceitar-custo]
//   assethub gastos

function opcao(args: string[], nome: string): string | undefined {
  const i = args.indexOf(`--${nome}`);
  return i >= 0 ? args[i + 1] : undefined;
}

async function principal(): Promise<void> {
  const [comando, alvo, ...resto] = process.argv.slice(2);
  const g = abrirAssetHub();
  let saida: unknown;
  switch (comando) {
    case 'buscar':
      saida = await buscar(g, {
        consulta: alvo ?? '',
        tipo: opcao(resto, 'tipo') as any,
        uso: opcao(resto, 'uso') as any,
        fontes: opcao(resto, 'fontes')?.split(','),
        limitePorFonte: Number(opcao(resto, 'limite') ?? 12),
      });
      break;
    case 'fontes':
      saida = await fontes(g);
      break;
    case 'historico':
      saida = historico(g, alvo ?? '', { limite: 30 });
      break;
    case 'baixar':
      saida = await baixarRef(g, { ref: alvo ?? '', formato: opcao(resto, 'formato'), aceitarCusto: resto.includes('--aceitar-custo') });
      break;
    case 'gastos':
      saida = gastos(g);
      break;
    default:
      saida = 'comandos: buscar <consulta>, fontes, historico <consulta>, baixar <ref>, gastos';
  }
  console.log(typeof saida === 'string' ? saida : JSON.stringify(saida, null, 2));
  g.memoria.fechar();
}

principal().catch((e) => {
  console.error(e?.message ?? e);
  process.exit(1);
});
