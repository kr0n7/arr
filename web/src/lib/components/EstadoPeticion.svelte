<script lang="ts">
	import type { EstadoPeticion } from '#lib/api/tipos.ts';
	import { ETIQUETA_PETICION } from '#lib/formato.ts';
	import Chip from './Chip.svelte';
	let { estado }: { estado: EstadoPeticion } = $props();
	const tipo = $derived(
		estado === 'disponible' ? 'ok' : estado === 'fallida' || estado === 'rechazada' ? 'error' : estado === 'pendiente' ? 'aviso' : 'acento'
	);
</script>

<Chip texto={ETIQUETA_PETICION[estado]} {tipo} />
