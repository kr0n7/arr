# web · GUI de Eco ARR

SPA en SvelteKit (Svelte 5) compilada a estático. El backend (FastAPI) la sirve en `/` desde `ECOARR_WEB_DIR` (`/app/web`) y atiende la API en `/api/v1` (contrato: `docs/API.md` del núcleo).

Móvil primero, tema oscuro propio, instalable como PWA.

## Pantallas

- **Inicio**: destacado con fondo difuminado, peticiones en curso y carruseles (tendencias, estrenos, películas, series, producción española, anime).
- **Buscar**: un solo cuadro, en español o título original, tildes opcionales, filtro película/serie. Busca mientras escribes sin bloquear el cuadro. Identidad única por TMDB (`tipo` + `tmdb_id`).
- **Ficha**: datos, estado en biblioteca, temporadas (las oficiales si la serie tiene mapa) con episodios desplegables, botón **Pedir** (temporadas o episodios sueltos) y seguimiento en vivo de la petición (estado, descarga con progreso, eventos).
- **Peticiones**: en curso / todas, progreso de descarga y uso del presupuesto de cada indexador (consultas y descargas por ventana).
- **Cuenta**: cerrar sesión, tokens de API (crear con ámbito, revocar), cambio de contraseña y accesos a Indexadores y Clientes de descarga.
- **Indexadores** (admin): alta con valores propuestos por tipo, pausa, límites, prueba y baja.
- **Clientes de descarga** (admin): Transmission o qBittorrent, prioridad (el menor es el preferido), pausa, prueba de conexión y baja.
- **Login**: usuario y contraseña (cookie `ecoarr_sesion`). Si el backend no tiene usuarios, ofrece crear el primer admin (`/auth/setup`).

## Desarrollo

```sh
npm install
npm run dev:mock     # sin backend: API simulada en el navegador (demo/demo, invitado/invitado)
npm run dev          # contra backend real; /api se reenvía a VITE_BACKEND (por defecto http://localhost:8080)
npm run check        # tipos
npm run build        # estático en build/ → copiar a /app/web
```

## Capa de API

- `src/lib/api/tipos.ts`: tipos del contrato (snake_case). Lo marcado **PROVISIONAL** aún no está en `docs/API.md`.
- `src/lib/api/cliente.ts`: interfaz `Api` + cliente HTTP (`credentials: same-origin`, cabecera `X-Requested-With: ecoarr` en escrituras, errores `{detail, codigo}` → `ApiError`). Admite token Bearer para uso fuera del navegador.
- `src/lib/api/mock/`: implementación simulada con el mismo contrato y usuarios de prueba `demo`/`invitado`. Solo existe en `--mode mock`: el build normal falla si detecta la marca del mock en la salida, así que el usuario demo no puede llegar a producción. Los usuarios reales los crea el backend (`/auth/setup` o `ECOARR_ADMIN_*`).

## Contratos

- API: [`docs/API.md`](../docs/API.md) y [`docs/CATALOGO.md`](../docs/CATALOGO.md). La temporada 0 son especiales: se muestran pero no se preseleccionan.
- Al añadir un método a `Api` hay que implementarlo también en el mock.
