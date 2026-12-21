<script lang="ts">
	let { texto, tipo = 'neutro' }: { texto: string; tipo?: 'ok' | 'aviso' | 'error' | 'acento' | 'neutro' } = $props();
</script>

{#if texto}<span class="chip {tipo}">{texto}</span>{/if}

<style>
	.chip {
		display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600;
		background: var(--chip-fondo); color: var(--texto); white-space: nowrap; backdrop-filter: blur(6px);
	}
	.ok { background: #34d39926; color: var(--ok); }
	.aviso { background: #fbbf2426; color: var(--aviso); }
	.error { background: #f8717126; color: var(--error); }
	.acento { background: #7c9cff26; color: var(--acento); }
</style>
