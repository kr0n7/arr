<script lang="ts">
	import { goto, refreshAll } from '$app/navigation';
	import { api, type Ambito } from '#lib/api/index.ts';
	import { haceCuanto } from '#lib/formato.ts';
	let { data } = $props();

	let nombre = $state('');
	let ambito = $state<Ambito>('lectura');
	let nuevo = $state<string | null>(null);
	let error = $state('');
	let actual = $state('');
	let nueva = $state('');
	let msgPass = $state('');

	const ambitos: { v: Ambito; t: string }[] = $derived([
		{ v: 'lectura', t: 'Lectura' },
		{ v: 'peticiones', t: 'Peticiones' },
		...(data.yo?.rol === 'admin' ? [{ v: 'admin' as Ambito, t: 'Admin' }] : [])
	]);

	async function crear(e: SubmitEvent) {
		e.preventDefault();
		error = '';
		try {
			nuevo = (await api.crearToken(nombre, ambito)).token;
			nombre = '';
			refreshAll();
		} catch (err) { error = (err as Error).message; }
	}
	async function revocar(id: number) {
		await api.revocarToken(id);
		refreshAll();
	}
	async function salir() {
		await api.logout().catch(() => {});
		goto('/login');
	}
	async function cambiar(e: SubmitEvent) {
		e.preventDefault();
		try {
			await api.cambiarPassword(actual, nueva);
			msgPass = 'Contraseña cambiada. Se han cerrado tus otras sesiones.';
			actual = nueva = '';
		} catch (err) { msgPass = (err as Error).message; }
	}
</script>

<svelte:head><title>Cuenta · Sparrow</title></svelte:head>

<div class="contenedor">
	<h1>Cuenta</h1>
	<section class="tarjeta fila">
		<div><strong>{data.yo?.usuario}</strong><div class="tenue pequeno">{data.yo?.rol === 'admin' ? 'Administrador' : 'Usuario'} · ámbito {data.yo?.ambito}</div></div>
		<button class="boton secundario" onclick={salir}>Cerrar sesión</button>
	</section>

	<a class="tarjeta fila enlace" href="/indexadores">
		<div><strong>Indexadores</strong><div class="tenue pequeno">{data.yo?.rol === 'admin' ? 'Añadir, quitar, parar y ajustar límites' : 'Ver límites y uso'}</div></div>
		<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M9 6l6 6-6 6" /></svg>
	</a>

	<a class="tarjeta fila enlace" href="/clientes">
		<div><strong>Clientes de descarga</strong><div class="tenue pequeno">{data.yo?.rol === 'admin' ? 'Transmission o qBittorrent: añadir, probar, carpetas y rutas' : 'Ver clientes'}</div></div>
		<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M9 6l6 6-6 6" /></svg>
	</a>

	{#if data.yo?.rol === 'admin'}
		<a class="tarjeta fila enlace" href="/carpetas">
			<div><strong>Carpetas de la biblioteca</strong><div class="tenue pequeno">Dónde van películas, series y anime</div></div>
			<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M9 6l6 6-6 6" /></svg>
		</a>
	{/if}

	<section class="tarjeta">
		<h2>Tokens de API</h2>
		<p class="tenue pequeno">Para scripts u otras herramientas: cabecera <code>Authorization: Bearer spw_…</code>. El token se muestra una sola vez.</p>
		<form class="crear" onsubmit={crear}>
			<input class="campo" placeholder="Nombre (p. ej. home-assistant)" bind:value={nombre} maxlength="60" required />
			<select class="campo" bind:value={ambito} aria-label="Ámbito">
				{#each ambitos as a}<option value={a.v}>{a.t}</option>{/each}
			</select>
			<button class="boton">Crear</button>
		</form>
		{#if error}<p class="error pequeno">{error}</p>{/if}
		{#if nuevo}
			<div class="nuevo">
				<div class="pequeno">Cópialo ahora, no se volverá a mostrar:</div>
				<code>{nuevo}</code>
			</div>
		{/if}
		<ul>
			{#each data.tokens as t (t.id)}
				<li class="fila">
					<div>
						<strong>{t.nombre}</strong> <span class="tenue pequeno">{t.ambito}</span>
						<div class="tenue pequeno">spw_{t.prefijo}_… · creado {haceCuanto(t.creado)}{t.ultimo_uso ? ` · usado ${haceCuanto(t.ultimo_uso)}` : ' · sin usar'}</div>
					</div>
					<button class="boton secundario" onclick={() => revocar(t.id)}>Revocar</button>
				</li>
			{:else}
				<li class="tenue pequeno">Sin tokens.</li>
			{/each}
		</ul>
	</section>

	<section class="tarjeta">
		<h2>Cambiar contraseña</h2>
		<form class="pass" onsubmit={cambiar}>
			<input class="campo" type="password" placeholder="Actual" bind:value={actual} autocomplete="current-password" required />
			<input class="campo" type="password" placeholder="Nueva (mín. 8)" bind:value={nueva} autocomplete="new-password" minlength="8" required />
			<button class="boton secundario">Cambiar</button>
		</form>
		{#if msgPass}<p class="pequeno">{msgPass}</p>{/if}
	</section>
</div>

<style>
	h1 { font-size: 24px; margin: 14px 0; }
	h2 { font-size: 16px; }
	.tarjeta { background: var(--superficie); border-radius: 14px; padding: 14px; margin-bottom: 12px; display: grid; gap: 12px; max-width: 720px; }
	.fila { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
	.tarjeta.fila { display: flex; }
	.enlace { color: inherit; }
	.pequeno { font-size: 12.5px; margin: 0; }
	.error { color: var(--error); }
	code { font-family: ui-monospace, monospace; font-size: 12px; word-break: break-all; }
	.crear { display: grid; grid-template-columns: 1fr auto auto; gap: 8px; }
	.crear select { width: auto; }
	.pass { display: grid; gap: 8px; }
	.nuevo { background: var(--superficie-2); border: 1px solid var(--acento); border-radius: var(--radio); padding: 10px; display: grid; gap: 6px; }
	ul { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
	@media (max-width: 480px) { .crear { grid-template-columns: 1fr 1fr; } .crear input { grid-column: 1 / -1; } }
	@media (min-width: 600px) { .pass { grid-template-columns: 1fr 1fr auto; } }
</style>
