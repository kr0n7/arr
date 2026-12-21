<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { api } from '#lib/api/index.ts';
	import Chip from '#lib/components/Chip.svelte';
	let { data } = $props();

	const esAdmin = $derived(data.yo?.rol === 'admin');
	// svelte-ignore state_referenced_locally
	let activos = $state<Set<string>>(new Set((data.proveedores ?? []).filter((p) => p.activo).map((p) => p.id)));
	let msg = $state('');
	let fallo = $state('');

	function alternar(id: string, marcado: boolean) {
		const copia = new Set(activos);
		if (marcado) copia.add(id);
		else copia.delete(id);
		activos = copia;
	}

	async function guardar(e: SubmitEvent) {
		e.preventDefault();
		msg = fallo = '';
		try {
			// El orden guardado es el del catálogo: es el orden en que se consulta cada fuente.
			const orden = (data.proveedores ?? []).map((p) => p.id).filter((id) => activos.has(id));
			await api.ponerAjuste('subtitulos.proveedores', orden);
			msg = 'Fuentes guardadas. Se aplican a las búsquedas de subtítulos a partir de ahora.';
			refreshAll();
		} catch (err) { fallo = (err as Error).message; }
	}
</script>

<svelte:head><title>Subtítulos · Sparrow</title></svelte:head>

<div class="contenedor">
	<h1>Fuentes de subtítulos</h1>

	{#if !data.proveedores}
		<p class="tenue">No se ha podido cargar el estado de las fuentes (hace falta ser administrador).</p>
	{:else}
		<form class="tarjeta" onsubmit={guardar}>
			<p class="tenue pequeno">
				Los indexadores de subtítulos que Sparrow consulta cuando un fichero no trae subtítulos
				en español. Se consultan en este orden y se queda el mejor candidato.
			</p>
			<ul class="fuentes">
				{#each data.proveedores as p (p.id)}
					<li class="fuente">
						<label class="cab-fuente">
							<input type="checkbox" checked={activos.has(p.id)} disabled={!esAdmin}
								onchange={(e) => alternar(p.id, e.currentTarget.checked)} />
							<strong>{p.nombre}</strong>
							{#if !activos.has(p.id)}<Chip texto="Desactivada" tipo="aviso" />{/if}
						</label>
						<p class="tenue pequeno">{p.descripcion}</p>
						<div class="estado">
							{#if p.requiere_cuenta}
								{#if p.credenciales_configuradas}
									<Chip texto="Credenciales guardadas" tipo="ok" />
								{:else}
									<Chip texto="Sin credenciales: no se consulta" tipo="error" />
								{/if}
							{:else}
								<Chip texto="Sin cuenta" tipo="ok" />
							{/if}
							{#if p.limite_diario}<span class="tenue pequeno">Límite de la cuenta: {p.limite_diario} descargas/día</span>{/if}
						</div>
					</li>
				{/each}
			</ul>
			<p class="tenue pequeno">
				Las credenciales de OpenSubtitles viven en el fichero de secretos del contenedor
				(<code>secretos.toml</code>, sección <code>[opensubtitles]</code>, claves <code>usuario</code> y
				<code>password</code>) y nunca pasan por la base de datos ni por esta página: desde aquí solo
				se puede activar o desactivar cada fuente. Para dar de alta la cuenta hay que escribirla
				en ese fichero y reiniciar el contenedor.
			</p>
			{#if esAdmin}<button class="boton" type="submit">Guardar</button>{/if}
			{#if msg}<p class="aviso-ok pequeno">{msg}</p>{/if}
			{#if fallo}<p class="error pequeno">{fallo}</p>{/if}
		</form>
	{/if}
</div>

<style>
	h1 { font-size: 24px; margin: 16px 0; }
	.tarjeta { background: var(--superficie); border: 1px solid var(--borde); border-radius: 14px; padding: 14px; display: grid; gap: 12px; max-width: 720px; }
	.pequeno { font-size: 12.5px; margin: 0; }
	.fuentes { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
	.fuente { background: var(--superficie-2); border-radius: var(--radio); padding: 12px; display: grid; gap: 6px; }
	.cab-fuente { display: flex; align-items: center; gap: 8px; font-size: 14.5px; cursor: pointer; }
	.cab-fuente input { width: 18px; height: 18px; accent-color: var(--acento); }
	.estado { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
	.aviso-ok { color: var(--ok); }
	.error { color: var(--error); }
	code { font-family: ui-monospace, monospace; font-size: 12px; }
</style>
