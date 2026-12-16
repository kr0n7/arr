<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api, ApiError, pistaDemo } from '#lib/api/index.ts';

	let usuario = $state('');
	let password = $state('');
	let enviando = $state(false);
	let error = $state('');
	let configurado = $state<boolean | null>(null);
	let pista = $state<string | null>(null);

	$effect(() => {
		pistaDemo().then((p) => (pista = p));
		api.estadoAuth().then((r) => (configurado = r.configurado)).catch(() => (configurado = true));
	});

	async function entrar(e: SubmitEvent) {
		e.preventDefault();
		enviando = true;
		error = '';
		try {
			if (configurado === false) await api.setup(usuario, password);
			else await api.login(usuario, password);
			const volver = page.url.searchParams.get('volver');
			await goto(volver?.startsWith('/') && !volver.startsWith('//') ? volver : '/', { refreshAll: true });
		} catch (err) {
			error = err instanceof ApiError
				? err.codigo === 'demasiados_intentos' ? 'Demasiados intentos. Espera unos minutos.' : err.estado === 401 ? 'Usuario o contraseña incorrectos' : err.message
				: 'No se pudo conectar con el servidor';
		} finally {
			enviando = false;
		}
	}
</script>

<svelte:head><title>Entrar · Sparrow</title></svelte:head>

<div class="pantalla">
	<form onsubmit={entrar}>
		<div class="marca"><span class="logo"></span>Sparrow</div>
		{#if configurado === false}
			<p class="tenue">Primer arranque: crea el usuario administrador.</p>
		{/if}
		<label>Usuario<input class="campo" bind:value={usuario} autocomplete="username" autocapitalize="none" required /></label>
		<label>Contraseña<input class="campo" type="password" bind:value={password} autocomplete={configurado === false ? 'new-password' : 'current-password'} minlength={configurado === false ? 8 : undefined} required /></label>
		{#if error}<p class="error">{error}</p>{/if}
		<button class="boton" disabled={enviando || configurado === null}>
			{enviando ? 'Entrando…' : configurado === false ? 'Crear y entrar' : 'Entrar'}
		</button>
		{#if pista}<p class="tenue pista">{pista}</p>{/if}
	</form>
</div>

<style>
	.pantalla {
		min-height: 100dvh; display: grid; place-items: center; padding: 24px;
		background: radial-gradient(60% 50% at 30% 20%, #7c9cff22, transparent), radial-gradient(50% 50% at 80% 80%, #a78bfa1c, transparent);
	}
	form { width: 100%; max-width: 360px; display: grid; gap: 16px; }
	.marca { display: flex; align-items: center; gap: 10px; font-size: 26px; font-weight: 800; margin-bottom: 8px; }
	.logo { width: 30px; height: 30px; border-radius: 8px; background: conic-gradient(from 200deg, var(--acento), var(--acento-2), var(--acento)); }
	label { display: grid; gap: 6px; font-size: 13px; color: var(--tenue); }
	p { margin: 0; font-size: 14px; }
	.error { color: var(--error); }
	.pista { font-size: 12.5px; text-align: center; }
</style>
