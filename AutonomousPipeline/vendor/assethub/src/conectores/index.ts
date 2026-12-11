import type { Conector } from '../tipos';
import { ambientcg } from './ambientcg';
import { gso } from './gso';
import { kenney } from './kenney';
import { nasa } from './nasa';
import { polyhaven } from './polyhaven';
import { polypizza } from './polypizza';
import { quaternius } from './quaternius';
import { sketchfab } from './sketchfab';
import { tripo } from './tripo';

/** Todos os sites ligados, na ordem em que aparecem na lista de fontes. Site novo: um arquivo aqui e uma linha abaixo. */
export const CONECTORES: Conector[] = [tripo, sketchfab, polyhaven, ambientcg, polypizza, kenney, quaternius, gso, nasa];
