<script lang="ts">
	import { tono } from '#lib/formato.ts';
	let { src, id }: { src: string | null; id: number } = $props();
	const h = $derived(tono(id));
</script>

<div class="fondo" style:--h={h} aria-hidden="true">
	{#if src}<img {src} alt="" />{/if}
	<div class="velo"></div>
</div>

<style>
	.fondo {
		position: absolute; inset: 0; overflow: hidden;
		background:
			radial-gradient(70% 90% at 75% 10%, hsl(var(--h) 55% 38%), transparent 70%),
			radial-gradient(60% 80% at 15% 30%, hsl(calc(var(--h) + 50) 45% 24%), transparent 70%),
			var(--fondo);
	}
	img { width: 100%; height: 100%; object-fit: cover; filter: blur(18px) saturate(1.2); transform: scale(1.15); opacity: .55; }
	.velo { position: absolute; inset: 0; background: linear-gradient(180deg, var(--velo-1) 0%, var(--velo-2) 60%, var(--fondo) 100%); }
</style>
