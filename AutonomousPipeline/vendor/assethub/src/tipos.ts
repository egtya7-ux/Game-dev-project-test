// O formato comum de tudo que vem dos sites. Cada conector traduz o site dele para estes tipos.

export type Tipo = 'modelo' | 'material' | 'hdri' | 'pack' | 'outro';

export interface Licenca {
  /** Código curto: CC0, CC-BY, CC-BY-SA, CC-BY-NC, CC-BY-ND, CC-BY-NC-SA, CC-BY-NC-ND, termos-do-site, desconhecida… */
  codigo: string;
  /** O texto que o site deu, como veio. */
  original?: string;
  /** Pode usar em jogo vendido ou com anúncio/compra dentro? "ver" = depende, leia os termos. */
  comercial: 'sim' | 'nao' | 'ver';
  /** Precisa dar crédito ao autor? */
  credito: boolean;
  /** Obriga a liberar o derivado com a mesma licença (SA)? */
  mesmaLicenca?: boolean;
  /** Proíbe modificar (ND)? */
  semModificar?: boolean;
  aviso?: string;
  url?: string;
}

export interface Custo {
  /** Créditos ou unidades pagas que o download gasta. 0 = grátis. */
  creditos: number;
  /** Nome da unidade, ex.: "créditos do Tripo". */
  unidade?: string;
  /** Também gasta de uma cota (ex.: downloads do mês)? */
  cota?: string;
  nota?: string;
}

export interface Achado {
  /** "fonte:id", o que as outras ferramentas recebem. */
  ref: string;
  fonte: string;
  id: string;
  nome: string;
  tipo: Tipo;
  pagina?: string;
  miniatura?: string;
  autor?: string;
  licenca: Licenca;
  custo: Custo;
  formatos?: string[];
  triangulos?: number;
  animado?: boolean;
  tags?: string[];
  /** Pontuação de relevância calculada pelo AssetHub (não vem do site). */
  pontos?: number;
  extra?: Record<string, unknown>;
}

export interface OpcoesBusca {
  tipo?: Tipo;
  limite: number;
}

export interface OpcoesDownload {
  formato?: string;
  resolucao?: string;
  /** Pasta onde o arquivo fica (já inclui fonte e id). */
  pasta: string;
}

export interface ResultadoDownload {
  arquivos: string[];
  formato?: string;
  nota?: string;
  /** Licença lida no próprio arquivo baixado (ex.: License.txt do pacote), que vale mais que a da busca. */
  licenca?: Licenca;
  /** Download em várias chamadas (pacote grande no Google Drive): o que ainda falta. A próxima chamada continua. */
  incompleto?: { faltam: string[]; total: number; motivo: string };
}

export interface Saldo {
  creditos: number;
  unidade: string;
  cota?: { usada: number; total: number; vence?: string };
}

export interface Prontidao {
  busca: boolean;
  download: boolean;
  motivo?: string;
}

export interface Contexto {
  cfg: import('./config').Config;
  http: import('./http').Http;
}

export interface Conector {
  nome: string;
  titulo: string;
  site: string;
  tipos: Tipo[];
  /** Licença típica, para a lista de fontes. */
  licencaTipica: string;
  pronto(ctx: Contexto): Prontidao;
  buscar(consulta: string, opcoes: OpcoesBusca, ctx: Contexto): Promise<Achado[]>;
  ver?(id: string, ctx: Contexto): Promise<Record<string, unknown>>;
  /** Custo real de baixar este item. Sem a função, o download é grátis. */
  custo?(id: string, ctx: Contexto): Promise<Custo>;
  saldo?(ctx: Contexto): Promise<Saldo | null>;
  baixar(id: string, opcoes: OpcoesDownload, ctx: Contexto): Promise<ResultadoDownload>;
}
