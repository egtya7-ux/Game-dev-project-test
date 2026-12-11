// Abre o AssetHub como o Claude abre (MCP por stdio) e chama as ferramentas. Uso: node scripts/testar-mcp.mjs "consulta"
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const raiz = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const cliente = new Client({ name: 'teste-assethub', version: '0.0.1' });
await cliente.connect(new StdioClientTransport({ command: process.execPath, args: [path.join(raiz, 'dist', 'index.js')] }));
const { tools } = await cliente.listTools();
console.log('ferramentas:', tools.map((t) => t.name).join(', '));
const chamar = async (name, args) => JSON.parse((await cliente.callTool({ name, arguments: args })).content[0].text);
const fontes = await chamar('assethub_fontes', {});
console.log('fontes:', fontes.map((f) => `${f.fonte}(${f.busca ? 'busca' : '-'}${f.download ? '+download' : ''}${f.saldo?.creditos !== undefined ? ` saldo ${f.saldo.creditos}` : ''})`).join(' '));
const b = await chamar('assethub_buscar', { consulta: process.argv[2] || 'treasure chest', limite_por_fonte: 6 });
console.log(`busca "${b.consulta}": ${b.total} achados, galeria ${b.galeria}`);
for (const a of b.achados.slice(0, 6)) console.log('  -', a.ref.slice(0, 50), '|', a.licenca, '|', a.custo);
const pago = b.achados.find((a) => a.custo !== 'grátis');
if (pago) console.log('trava:', JSON.stringify(await chamar('assethub_baixar', { ref: pago.ref })).slice(0, 220));
const h = await chamar('assethub_historico', { consulta: (process.argv[2] || 'treasure chest').split(' ')[0], limite: 3 });
console.log('histórico:', h.length, 'achados guardados, ex.:', h[0]?.nome);
console.log('gastos:', JSON.stringify(await chamar('assethub_gastos', {})).slice(0, 160));
await cliente.close();
