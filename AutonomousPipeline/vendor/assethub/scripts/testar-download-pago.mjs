// Testa o download pago de ponta a ponta pelo MCP. GASTA créditos: só rode quando quiser pagar por um download de teste.
// Uso: node scripts/testar-download-pago.mjs <fonte> "<consulta>" --gastar
// Faz: busca → baixar sem aceitar_custo (tem de voltar precisa_ok) → baixar com aceitar_custo → confere o arquivo,
// o gasto medido e o assethub_gastos.
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const [fonte, consulta] = process.argv.slice(2);
if (!process.argv.includes('--gastar') || !fonte || !consulta) {
  console.log('uso: node scripts/testar-download-pago.mjs <fonte> "<consulta>" --gastar   (gasta créditos)');
  process.exit(2);
}
const raiz = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const cli = new Client({ name: 'testar-download-pago', version: '0.0.1' });
await cli.connect(new StdioClientTransport({ command: process.execPath, args: [path.join(raiz, 'dist', 'index.js')] }));
const chamar = async (name, args) => {
  const r = await cli.callTool({ name, arguments: args });
  return { erro: Boolean(r.isError), dados: JSON.parse(r.content[0].text) };
};

const antes = (await chamar('assethub_gastos', {})).dados.gasto_hoje;
const { dados: busca } = await chamar('assethub_buscar', { consulta, fontes: [fonte], limite_por_fonte: 20, galeria: false });
const jaBaixados = new Set((await chamar('assethub_gastos', {})).dados.ultimos_downloads.map((d) => d.ref));
const alvo = busca.achados.find((a) => a.custo !== 'grátis' && !jaBaixados.has(a.ref));
if (!alvo) throw new Error('nenhum achado pago novo nessa busca');
console.log('alvo:', alvo.ref, '|', alvo.nome, '|', alvo.custo);

const semOk = (await chamar('assethub_baixar', { ref: alvo.ref })).dados;
console.log('1) sem aceitar_custo:', semOk.precisaOk ? `precisa_ok, custo ${semOk.custo.creditos}, saldo ${semOk.saldo?.creditos}` : JSON.stringify(semOk));
if (!semOk.precisaOk) throw new Error('a trava não segurou');

const inicio = Date.now();
const { erro, dados: r } = await chamar('assethub_baixar', { ref: alvo.ref, aceitar_custo: true });
console.log(`2) com aceitar_custo (${Math.round((Date.now() - inicio) / 1000)} s):`, erro ? r.erro : `baixado=${r.baixado}, saldo ${r.saldoAntes} → ${r.saldoDepois}, gasto medido ${r.gastoMedido}, ${r.nota ?? ''}`);
if (!r.baixado) process.exit(1);
for (const f of r.arquivos) {
  const cab = fs.readFileSync(f).subarray(0, 4).toString();
  console.log('   arquivo:', f, `${(fs.statSync(f).size / 1e6).toFixed(1)} MB`, cab === 'glTF' ? '(GLB válido)' : `(cabeçalho ${JSON.stringify(cab)})`);
}
console.log('   licença:', r.arquivoDeLicenca && fs.existsSync(r.arquivoDeLicenca) ? 'LICENCA.txt gravado' : 'SEM LICENCA.txt');
const depois = (await chamar('assethub_gastos', {})).dados;
console.log(`3) assethub_gastos: hoje ${antes} → ${depois.gasto_hoje} (limite ${depois.limite_do_dia}); último: ${depois.ultimos_downloads[0]?.ref}`);
await cli.close();
