<script lang="ts">
	import type { EstadoBiblioteca } from '#lib/api/tipos.ts';
	import { ETIQUETA_BIBLIOTECA } from '#lib/formato.ts';
	import Chip from './Chip.svelte';
	let {
		estado,
		esSerie = false,
		enEmision = false,
		faltan = 0
	}: { estado: EstadoBiblioteca; esSerie?: boolean; enEmision?: boolean; faltan?: number } = $props();
	const tipo = $derived(
		({ disponible: 'ok', parcial: 'aviso', descargando: 'acento', pedido: 'acento', vigilado: 'neutro', no_disponible: 'neutro' } as const)[estado]
	);
	// Con el detalle, «disponible» se distingue: completa o en emisión al día;
	// y «parcial» dice cuántos emitidos faltan.
	const texto = $derived(
		estado === 'disponible' && esSerie
			? enEmision
				? 'En emisión · al día'
				: 'Completa'
			: estado === 'parcial' && faltan > 0
				? `Parcial · te faltan ${faltan} episodio${faltan === 1 ? '' : 's'}`
				: ETIQUETA_BIBLIOTECA[estado]
	);
</script>

<Chip {texto} {tipo} />
