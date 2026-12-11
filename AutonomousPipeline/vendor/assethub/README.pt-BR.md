# AssetHub

Servidor MCP que busca em 9 sites de assets 3D de uma vez e mostra a licença e o custo de cada modelo, textura e HDRI.

Ligue no Claude Code (ou em qualquer cliente MCP), e a sua IA faz uma pergunta só. Ela recebe uma lista única do Sketchfab, Poly Haven, ambientCG, Poly Pizza, Kenney, Quaternius, Gazebo Fuel (Google Scanned Objects), NASA 3D Resources e da biblioteca pública do Tripo Studio, e baixa o que você escolher com um arquivo de licença ao lado.

[Read in English](README.md)

[![Licença: MIT](https://img.shields.io/github/license/FFloriani/assethub)](LICENSE)
[![Node](https://img.shields.io/badge/node-%E2%89%A522.13-339933)](package.json)

[Por que existe](#por-que-existe) · [Sites](#sites) · [Instalar](#instalar) · [Ligar na IA](#ligar-na-sua-ia) · [Ferramentas](#ferramentas) · [Configuração](#configuração) · [Testes](#testes) · [Site novo](#ligar-um-site-novo)

<img src="docs/galeria-dragon.jpg" alt="Galeria do AssetHub da busca &quot;dragon&quot;: resultados do Tripo, do Sketchfab e do Google Scanned Objects lado a lado, cada cartão com o site, a licença (por exemplo CC-BY, uso comercial, dar crédito) e o custo do download" width="720">

## Por que existe

- **A dor:** os assets de jogo estão espalhados em muitos sites. Cada um tem a sua busca, o seu jeito de escrever a licença e o seu caminho de download. Achar um dragão que dá para usar vira cinco abas e cinco páginas de licença.
- **O que muda aqui:** uma busca devolve uma lista só, intercalando os sites, com a licença lida em cada item ("uso comercial", "dar crédito", "NÃO comercial", "confira"). O download vem com um `LICENCA.txt` com o autor, a fonte e a linha de crédito.
- **Download pago nunca sai sem querer:** o download que gasta créditos devolve antes o custo e o seu saldo, e só sai numa segunda chamada com `aceitar_custo: true`. O limite do dia fica no código, não no prompt.
- **O que não faz:** não gera modelo, não limpa malha nem faz retopologia, e não garante licença. Ele mostra o que cada site diz.

## O que faz

- **Uma busca, todos os sites (`assethub_buscar`):** pergunta a todos ao mesmo tempo. Um site que falha ou demora aparece com o erro, sem derrubar a busca. Quem tem as suas palavras no nome vem primeiro.
- **Filtro de licença:** `uso: "comercial"` deixa só o que serve para jogo comercial, e `uso: "cc0"` deixa só domínio público. As licenças CC são separadas em BY, NC, ND e SA, e licença editorial conta como não comercial.
- **Filtro de tipo:** `modelo` (modelos, incluindo pacotes), `material` (texturas PBR), `hdri`, `pack`.
- **Galeria:** cada busca grava uma página HTML com fotos, licença, custo e filtros por site, licença e grátis.
- **Download com crédito (`assethub_baixar`):** GLB, glTF com texturas, FBX, OBJ, HDR ou o zip do site, salvo em `downloads/<site>/<item>/` com um `LICENCA.txt`, que traz a linha de crédito exata quando a licença exige.
- **Trava de custo:** o saldo é lido antes e depois de cada download pago, e o gasto registrado é o medido. `assethub_gastos` mostra o gasto do dia.
- **Memória (`assethub_historico`):** tudo que já apareceu nas buscas fica guardado no PC (SQLite), para procurar de novo sem perguntar aos sites.
- **Download longo em partes:** pacote da Quaternius no Google Drive vem um arquivo por vez, até 40 s por chamada. A chamada seguinte continua de onde parou.

## Sites

| Site | O que tem | Licença | Precisa de | Download |
|---|---|---|---|---|
| Tripo Studio (biblioteca pública) | modelos gerados por IA | termos do Tripo (não deixam claro para terceiros) | o cookie de login do site | **5 créditos do Tripo cada**, mesmo se o modelo já estiver exportado |
| Sketchfab | modelos baixáveis | por modelo (CC0, CC BY e variantes, Standard) | busca: nada; download: API token | grátis |
| Poly Haven | modelos, texturas, HDRIs | CC0 | nada | grátis |
| ambientCG | texturas PBR, HDRIs, alguns modelos | CC0 | nada | grátis (zip) |
| Poly Pizza | modelos low poly | CC0 ou CC BY, por modelo | nada (lê o site); com chave, usa a API oficial | grátis (GLB) |
| Kenney | pacotes de jogo (3D, 2D, áudio) | CC0 | nada | grátis (zip do pacote) |
| Quaternius | pacotes de modelos | CC0 nos pacotes antigos (o License.txt deles diz); Quaternius Asset License v1.0 nos novos | nada | grátis: pacote antigo pela pasta pública do Google Drive, no formato escolhido; novo pelo itch.io (zip) |
| Gazebo Fuel (Google Scanned Objects) | objetos reais escaneados em 3D | por modelo (a maioria CC BY 4.0) | nada | grátis (zip com OBJ e texturas) |
| NASA 3D Resources | naves, sondas, planetas | livre de copyright; valem as regras da marca NASA | nada | grátis |

O conector do Tripo usa a API interna do site com o seu login, não a API paga do Tripo. Os [Termos do Tripo](https://www.tripo3d.ai/terms) proíbem software automatizado e raspagem do site: o risco é da conta que usa.

## Instalar

Precisa do Node 22.13+ (testado no 24).

```bash
git clone https://github.com/FFloriani/assethub.git
cd assethub
npm install
npm run build
node dist/cli.js buscar "treasure chest"
```

O último comando mostra uma lista em JSON (`total`, `fontes`, `achados`) e grava a galeria em `galerias/`. O Tripo fica desligado até você pôr o login dele.

## Ligar na sua IA

No Claude Code (troque pelo seu caminho; no Windows, barra normal funciona):

```bash
claude mcp add-json assethub '{"type":"stdio","command":"node","args":["/caminho/do/assethub/dist/index.js"]}' --scope user
```

Outros clientes MCP usam o mesmo comando e argumento na configuração JSON:

```json
{
  "mcpServers": {
    "assethub": { "command": "node", "args": ["/caminho/do/assethub/dist/index.js"] }
  }
}
```

Depois é só pedir, por exemplo: *"acha um baú low poly que eu possa usar num jogo comercial"*.

## Ferramentas

| Ferramenta | O que faz |
|---|---|
| `assethub_buscar` | busca em todos os sites ao mesmo tempo. Recebe `consulta`, `tipo`, `uso`, `fontes`, `limite_por_fonte`, `limite_total` e `galeria`, e devolve refs (`site:id`), licença, custo, triângulos, página e miniatura |
| `assethub_ver` | detalhe de um resultado pela `ref` |
| `assethub_baixar` | baixa e grava o `LICENCA.txt`. Download pago só sai com `aceitar_custo: true` |
| `assethub_fontes` | quais sites estão ligados, o que falta (chave, token, login) e o saldo dos pagos |
| `assethub_historico` | procura no que já apareceu antes, sem internet |
| `assethub_galeria` | grava de novo a galeria de uma busca antiga |
| `assethub_gastos` | gasto do dia, limite e os últimos downloads com o saldo antes e depois |

## Configuração

Copie `config.exemplo.json` para `config.local.json`. O arquivo local fica fora do git, porque guarda logins.

| Chave | O que é |
|---|---|
| `tripo.sessao` | o cookie `ory_kratos_session` de uma sessão logada no Tripo Studio. Dura 30 dias; o token de 15 minutos é renovado sozinho |
| `tripo.dispositivo` | o `x-tripo-device-id` que o seu navegador envia |
| `sketchfab.token` | o seu API token, em <https://sketchfab.com/settings/password> (só para baixar) |
| `polypizza.chave` | chave opcional, em <https://poly.pizza/settings/api> |
| `pasta_downloads` | onde os downloads ficam (padrão: `downloads/` nesta pasta) |
| `limite_creditos_por_dia` | teto de créditos pagos por dia, somando todos os sites (padrão 25) |

As variáveis de ambiente valem mais que o arquivo: `TRIPO_SESSION`, `SKETCHFAB_API_TOKEN`, `POLY_PIZZA_API_KEY`, `ASSETHUB_CONFIG`, `ASSETHUB_DOWNLOADS`, `ASSETHUB_BANCO`.

## Linha de comando

As mesmas ações sem IA, úteis para testar:

```bash
node dist/cli.js buscar "wood planks" --tipo material --uso cc0
node dist/cli.js fontes
node dist/cli.js historico "dragon"
node dist/cli.js baixar polyhaven:Barrel_01 --formato gltf
node dist/cli.js gastos
```

Download pago precisa de `--aceitar-custo`.

## Testes

- `npm test`: 34 testes, sem internet. Cobrem a leitura de licenças, a ordem, os filtros, a trava de custo (inclusive o download pago que falha no meio), a memória, os leitores de HTML e cada conector com respostas de exemplo.
- `node scripts/testar-tudo.mjs`: 42 itens ao vivo pelo MCP, do jeito que a IA usa. Cobrem busca, detalhe e download de verdade em cada site, com cada arquivo conferido pelos primeiros bytes, mais as recusas, os filtros, o histórico, a galeria e dois clientes ao mesmo tempo. Não gasta nada.
- `node scripts/testar-download-pago.mjs tripo "<consulta>" --gastar`: o caminho pago de ponta a ponta. **Gasta créditos.**

Última rodada (29/10/2026): 41 de 42 itens ao vivo ([relatório](docs/teste-completo-2026-10-29.txt)). O que faltou foi um pacote popular da Quaternius no Google Drive, que o Google respondeu com "Quota exceeded … pode levar até 24 horas". Vieram 47 dos 57 arquivos, todos conferidos.

<details>
<summary>Downloads abertos no Blender</summary>

<img src="docs/downloads-no-blender.png" alt="Três downloads renderizados no Blender: um barril do Poly Haven com 4 texturas, o módulo lunar Apollo da NASA e uma torre do Castle Kit da Kenney" width="720">

</details>

## Solução de problemas

- **"o Tripo recusou: a conta está no limite de tarefas ao mesmo tempo":** tem uma geração rodando no seu Tripo Studio. Espere terminar; o Tripo cancela a cobrança da tentativa recusada.
- **O download volta com `parcial: true`:** o Google Drive está limitando a velocidade. Chame `assethub_baixar` de novo mais tarde com a mesma `ref` e a mesma pasta; ele continua.
- **"o site devolveu uma página … em vez do arquivo":** o site mandou uma página de erro (cota, checagem de robô) no lugar do arquivo. Nada foi salvo com o nome do modelo.
- **Python ou Blender travam sem saída no Windows** (só nos scripts de apoio, não no servidor): o serviço WMI travado faz o Python 3.12+ esperar para sempre em `platform.system()`. Rode com `PYTHONPATH=scripts/semwmi`; no Blender, junte `--python-use-system-env`.

## Ligar um site novo

Cada site é um arquivo em `src/conectores/` que implementa a interface `Conector` de `src/tipos.ts`. O passo a passo, que o Claude Code pode seguir como skill, está em [skill/assethub-novo-site/SKILL.md](skill/assethub-novo-site/SKILL.md). A ordem é: API oficial primeiro, depois lista pública em HTML, depois a gravação do site (HAR) virando cliente com o [reverse-api-engineer](https://github.com/kalil0321/reverse-api-engineer).

## Status

Experimental (0.1.0), testado no Windows 11 com Node 24 e Claude Code. Os sites mudam as páginas sem aviso, então um conector pode quebrar; issues são bem-vindas.

## Créditos e licença

Os conectores de Poly Haven, ambientCG, Sketchfab, Poly Pizza, Kenney, Quaternius, Google Scanned Objects e NASA são versões em TypeScript dos provedores de assets do [dcc-mcp](https://github.com/dcc-mcp), com licença MIT, corrigidos onde os sites tinham mudado. Detalhes em [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

[MIT](LICENSE) © 2026 Felipe Floriani. Os assets que você baixa seguem as licenças deles.
