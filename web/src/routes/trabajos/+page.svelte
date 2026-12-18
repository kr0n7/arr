<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import type { EstadoTrabajo } from '#lib/api/tipos.ts';
	import { fechaHora, haceCuanto } from '#lib/formato.ts';
	import Chip from '#lib/components/Chip.svelte';
	let { data } = $props();

	let filtro = $state<'todos' | EstadoTrabajo>('todos');
	const lista = $derived(filtro === 'todos' ? data.trabajos : data.trabajos.filter((t) => t.estado === filtro));
	const hayActivos = $derived(data.trabajos.some((t) => t.estado === 'en_curso' || t.estado === 'pendiente'));

	$effect(() => {
		if (!hayActivos) return;
		const h = setInterval(() => refreshAll(), 5000);
		return () => clearInterval(h);
	});

	const ETIQUETA: Record<EstadoTrabajo, string> = {
		pendiente: 'Pendiente',
		en_curso: 'En curso',
		hecho: 'Hecho',
		fallido: 'Fallido',
		cancelado: 'Cancelado'
	};
	const TONO: Record<EstadoTrabajo, 'ok' | 'aviso' | 'error' | 'acento' | 'neutro'> = {
		pendiente: 'neutro',
		en_curso: 'acento',
		hecho: 'ok',
		fallido: 'error',
		cancelado: 'aviso'
	};
	const FILTROS: { id: 'todos' | EstadoTrabajo; texto: string }[] = [
		{ id: 'todos', texto: 'Todos' },
		{ id: 'en_curso', texto: 'En curso' },
		{ id: 'pendiente', texto: 'Pendientes' },
		{ id: 'fallido', texto: 'Fallidos' },
		{ id: 'hecho', texto: 'Hechos' }
	];
</script>

<svelte:head><title>Trabajos · Sparrow</title></svelte:head>

<div class="contenedor">
	<h1>Trabajos</h1>
	<p class="tenue pequeno">Cola de trabajos del sistema: qué se está haciendo, qué ha fallado y cuándo.</p>

	<div class="filtros">
		{#each FILTROS as f (f.id)}
			<button class:activo={filtro === f.id} onclick={() => (filtro = f.id)}>{f.texto}</button>
		{/each}
	</div>

	{#if !lista.length}
		<p class="tenue vacio">Sin trabajos{filtro !== 'todos' ? ' en este estado' : ''}.</p>
	{/if}

	<div class="lista">
		{#each lista as t (t.id)}
			<div class="item">
				<div class="fila">
					<span class="tipo">{t.tipo}</span>
					<Chip texto={ETIQUETA[t.estado]} tipo={TONO[t.estado]} />
				</div>
				<div class="tenue pequeno">
					Creado {fechaHora(t.creado)} ({haceCuanto(t.creado)})
					{#if t.iniciado} · iniciado {fechaHora(t.iniciado)}{/if}
					{#if t.terminado} · terminado {fechaHora(t.terminado)}{/if}
					{#if t.intentos > 0} · {t.intentos}/{t.max_intentos} intentos{/if}
				</div>
				{#if t.error}<div class="error pequeno">{t.error}</div>{/if}
			</div>
		{/each}
	</div>
</div>

<style>
	h1 { font-size: 24px; margin: 14px 0 4px; }
	.pequeno { font-size: 12.5px; }
	.filtros { display: flex; gap: 8px; margin: 16px 0 12px; flex-wrap: wrap; }
	.filtros button { border: 1px solid var(--borde); background: transparent; padding: 6px 14px; border-radius: 999px; color: var(--tenue); cursor: pointer; }
	.filtros button.activo { background: var(--texto); color: var(--fondo); border-color: var(--texto); font-weight: 600; }
	.lista { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; }
	.item { display: grid; gap: 6px; padding: 10px; background: var(--superficie); border-radius: 12px; }
	.fila { display: flex; justify-content: space-between; gap: 8px; align-items: center; min-width: 0; }
	.tipo { flex: 1 1 auto; min-width: 0; font-weight: 600; font-size: 13.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.fila :global(.chip) { flex: none; }
	.error { color: var(--error); word-break: break-word; }
	.vacio { text-align: center; margin-top: 30px; }
	@media (min-width: 900px) { .lista { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
