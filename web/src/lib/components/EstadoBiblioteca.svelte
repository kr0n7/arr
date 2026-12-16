<script lang="ts">
	import type { EstadoBiblioteca } from '#lib/api/tipos.ts';
	import { ETIQUETA_BIBLIOTECA } from '#lib/formato.ts';
	import Chip from './Chip.svelte';
	let { estado }: { estado: EstadoBiblioteca } = $props();
	const tipo = $derived(
		({ disponible: 'ok', parcial: 'aviso', descargando: 'acento', pedido: 'acento', vigilado: 'neutro', no_disponible: 'neutro' } as const)[estado]
	);
</script>

<Chip texto={ETIQUETA_BIBLIOTECA[estado]} {tipo} />
