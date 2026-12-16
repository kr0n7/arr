# web · GUI de Sparrow

SPA en SvelteKit (Svelte 5) compilada a estático. El backend (FastAPI) la sirve en `/` desde `SPARROW_WEB_DIR` (`/app/web`) y atiende la API en `/api/v1` (contrato: [docs/API.md](../docs/API.md)).

Móvil primero, tema oscuro propio, instalable como PWA.

## Pantallas

- **Inicio**: destacado con fondo difuminado, peticiones en curso y carruseles (tendencias, estrenos, películas, series, producción española, anime).
- **Buscar**: un solo cuadro, en español o título original, tildes opcionales, filtro película/serie. Identidad única por TMDB (`tipo` + `tmdb_id`).
- **Ficha**: datos, estado en biblioteca, temporadas (oficiales si hay mapa) y episodios sueltos, botón **Pedir** y seguimiento en vivo (estado, descarga con progreso, eventos).
- **Peticiones**: en curso / todas, progreso de descarga y uso del presupuesto de cada indexador.
- **Cuenta**: cerrar sesión, tokens de API, cambio de contraseña y, para administradores, **Indexadores**, **Clientes de descarga** y **Carpetas** de la biblioteca.
- **Login**: usuario y contraseña. Si el backend no tiene usuarios, ofrece crear el primer admin (`/auth/setup`).

## Desarrollo

```sh
npm install
npm run dev:mock     # sin backend: API simulada en el navegador (demo/demo, invitado/invitado)
npm run dev          # contra backend real; /api se reenvía a VITE_BACKEND (por defecto http://localhost:8080)
npm run check        # tipos
npm run build        # estático en build/ → copiar a /app/web
```

## Capa de API

- `src/lib/api/tipos.ts`: tipos del contrato (snake_case).
- `src/lib/api/cliente.ts`: interfaz `Api` + cliente HTTP (`credentials: same-origin`, cabecera `X-Requested-With: sparrow` en escrituras, errores `{detail, codigo}` → `ApiError`). Admite token Bearer para uso fuera del navegador.
- `src/lib/api/mock/`: implementación simulada con el mismo contrato. Al añadir un método a `Api` hay que implementarlo también aquí. Solo existe en `--mode mock`: el build normal falla si detecta la marca del mock en la salida, así que el usuario demo no puede llegar a producción.
