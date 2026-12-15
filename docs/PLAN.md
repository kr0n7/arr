# Plan: app ARR unificada

Fecha: 15-12-2026. Estado: propuesta, sin implementar. Datos del NAS leídos hoy en solo lectura.

## 1. Resumen y decisión clave

Propuesta: **una app nueva, «Portal», que sustituye a Seerr y orquesta Prowlarr, Sonarr, Radarr y Bazarr, todo en un único contenedor y con un único PostgreSQL**. Desde el móvil solo ves el Portal: búsqueda, novedades, peticiones y estado. Las UIs de Sonarr, Radarr, Prowlarr y Bazarr quedan como paneles de administración internos.

**No propongo reescribir Sonarr, Radarr, Prowlarr ni Bazarr.** Motivo: el valor está en su motor (parseo de releases, decisiones de calidad, importación con hardlinks, renombrado, definiciones Cardigann de HD-Olimpo y PuntoTorrent que mantiene la comunidad). Reescribirlo son años de trabajo y perderías las actualizaciones. Lo que sí es nuevo es la capa de arriba, que es lo que pides: una entrada única, una BBDD única y un control centralizado de peticiones a indexadores.

## 2. Situación actual (verificada hoy)

| App | Imagen | BBDD | Datos | RAM reposo |
|---|---|---|---|---|
| Seerr | seerr-team/seerr v3.5.2 | SQLite 385 KB (+WAL 4 MB) | 542 media, 5 peticiones, 2 usuarios | 149 MiB |
| Sonarr | linuxserver 4.0.20 | SQLite 93 MB + logs 1,8 MB | 120 series, 17.743 episodios, 8.128 ficheros | 200 MiB |
| Radarr | linuxserver 7.0.3 | SQLite 14 MB + logs 1,4 MB | 176 películas, 174 ficheros | 151 MiB |
| Prowlarr | linuxserver 3.1.0 | SQLite 1,1 MB | HD-Olimpo y PuntoTorrent (Cardigann), 300 consultas y 10 grabs/día cada uno | 147 MiB |
| Bazarr | linuxserver 1.6.2 | SQLite 16,6 MB (+WAL 5 MB) | 120 series, 174 películas | 375 MiB |

- Compose en `/volume1/docker/arr/compose.yaml`, red bridge por defecto, sin healthchecks. PUID 1026, PGID 100.
- Transmission es paquete DSM (no docker), 192.168.1.100:9091. Biblioteca `/volume1/plex` montada como `/data`.
- Prowlarr sincroniza (fullSync) con Sonarr y Radarr usando `prowlarrUrl=http://prowlarr:9696`.
- Seerr llama a Sonarr/Radarr por la IP del NAS.
- Sonarr, Radarr y Prowlarr están en LogLevel=debug (escrituras de más).
- NAS: DS920+, J4125, 7,6 GB RAM, 3,7 GB disponibles y 1,8 GB de swap en uso. /volume1 al 69 %, en JBOD sin redundancia.

## 3. Arquitectura objetivo

```
Móvil (PWA) ──HTTPS──▶ Portal :8080 ─┬─▶ API Sonarr / Radarr / Bazarr / Prowlarr (escrituras)
                                     ├─▶ TMDB (novedades, búsqueda, fichas)
                                     ├─▶ PostgreSQL (BBDD propia + lectura de las de las *arr)
                                     └─ Gobernador de indexadores (proxy Torznab)
Sonarr / Radarr ──Torznab──▶ Gobernador ──▶ Prowlarr ──▶ HD-Olimpo / PuntoTorrent
Sonarr / Radarr ──▶ Transmission (DSM) ──▶ /volume1/plex ──▶ Plex (fuera, no se toca)
Sonarr / Radarr ──webhook──▶ Portal (grab, import, fallo)
```

**Contenedor único `arr`** (imagen propia construida desde kr0n7/arr, publicada en ghcr.io):
- Supervisor s6-overlay con un servicio por proceso: postgres, prowlarr, sonarr, radarr, bazarr, portal. Si uno cae, s6 lo reinicia solo a él.
- Binarios oficiales de cada app con versión fijada (los mismos que usa linuxserver). Actualizar = subir versión en el repo y reconstruir la imagen en GitHub Actions.
- Volúmenes: `/config/<app>` (se reutilizan las carpetas actuales de `/volume1/docker/arr/<app>`), `/config/postgres`, `/data` → `/volume1/plex`.
- Puerto expuesto: solo el del Portal. Las UIs de admin, servidas por el Portal en `/admin/sonarr`, `/admin/radarr`, etc. (con URL base de cada app) y solo para tu usuario.

Contrapartida, para que decidas con datos: un contenedor único acopla las actualizaciones y un fallo de imagen tumba todo. Lo mitigo con versiones fijadas, s6 y el compose actual guardado como vuelta atrás. Si algún día prefieres un compose de 6 servicios, el diseño se separa sin cambiar código.

**Portal (lo único nuevo):** TypeScript, SvelteKit (web + API en un proceso, ligero para el J4125) y acceso a Postgres con Kysely. PWA instalable en el iPhone. Idioma es-ES y región ES en TMDB (Seerr ahora está en inglés y sin región).

## 4. Base de datos única

Las cinco apps admiten PostgreSQL de forma nativa: Sonarr/Radarr/Prowlarr ([wiki Servarr](https://wiki.servarr.com/sonarr/postgres-setup)), Bazarr ([wiki Bazarr](https://wiki.bazarr.media/Additional-Configuration/PostgreSQL-Database/)) y Seerr ([docs Seerr](https://docs.seerr.dev/extending-seerr/database-config/)).

Diseño:
- **Un único PostgreSQL** dentro del contenedor. Bases: `sonarr_main`, `sonarr_log`, `radarr_main`, `radarr_log`, `prowlarr_main`, `prowlarr_log`, `bazarr`, `portal`. Las *arr exigen base principal y de logs separadas y no admiten esquemas propios, por eso no se puede meter todo en una sola base sin trucos no soportados.
- **El Portal bebe de las mismas bases que el resto**: con `postgres_fdw` importa en `portal` los esquemas `sonarr`, `radarr`, `bazarr` y `prowlarr` como tablas foráneas de solo lectura (rol sin permisos de escritura). No hay catálogo duplicado: el estado de una película o serie se lee de las tablas de Radarr/Sonarr al momento. Seerr, en cambio, mantiene su propia tabla `media` sincronizada (los 542 registros de hoy).
- **Escrituras solo por API** (añadir serie, buscar, borrar). Escribir directo en tablas de las *arr rompería sus invariantes y migraciones.

Modelo propio del Portal (base `portal`):
- `usuario` (id, nombre, rol admin/usuario, origen de login, cuota de peticiones).
- `peticion` (id, usuario, tipo película/serie, tmdb_id, tvdb_id, estado pendiente/aprobada/descargando/disponible/fallida/rechazada, raíz destino, perfil de calidad, id en Radarr/Sonarr, fechas).
- `peticion_temporada` (peticion, número, estado).
- `presupuesto_indexador` (ámbito global o por indexador, ventana hora/día, máx. consultas, máx. grabs, concurrencia).
- `llamada_indexador` (fecha, origen sonarr/radarr/portal/rss, indexador, tipo consulta/grab, resultado, latencia). Es el registro para auditar y cobrar del presupuesto.
- `evento` (webhooks de Sonarr/Radarr/Bazarr).
- `cache_tmdb` (tendencias y fichas con caducidad).
- Vistas: `v_estado_pelicula`, `v_estado_serie` (unen tablas foráneas de Radarr/Sonarr con ficheros y subtítulos de Bazarr).

## 5. Límite de peticiones a indexadores

Dos capas:
1. **Prowlarr por indexador** (ya existe): queryLimit, grabLimit y unidad (hoy 300 consultas y 10 grabs al día). El Portal los lee y edita por la API de Prowlarr, así se gestionan desde un solo sitio.
2. **Gobernador global en el Portal**: un proxy Torznab entre Sonarr/Radarr y Prowlarr. Se cambia `prowlarrUrl` de las aplicaciones en Prowlarr a la URL del proxy; con fullSync, Sonarr y Radarr quedan apuntando al Portal sin tocarlos a mano. El proxy aplica un cubo de tokens (máximo por hora y por día, concurrencia 1-2, intervalo mínimo entre llamadas), registra cada llamada en `llamada_indexador` y, si se supera el presupuesto, responde 429. Las búsquedas que lanza el propio Portal consultan el presupuesto antes de llamar.

A validar en la fase 0: que `prowlarrUrl` es la URL que se escribe en los indexadores sincronizados, y cómo reaccionan Sonarr/Radarr a un 429 (si desactivan el indexador temporalmente). Si el 429 da problemas, plan B: el proxy encola en lugar de rechazar, o quedarse solo con los límites de Prowlarr más el presupuesto de las búsquedas del Portal.

## 6. Flujo de una petición

1. Buscas o ves novedades (TMDB es-ES). Cada ficha muestra el estado real leído de Radarr/Sonarr: en biblioteca, faltan episodios, descargando, no está.
2. Pides. Tus peticiones se aprueban solas; las de otro usuario quedan pendientes.
3. El Portal decide raíz y perfil con las reglas actuales: anime (keyword TMDB 210024, o animación más japonés) → `Anime/Peliculas` o `Anime/Series` (Sonarr tipo anime); resto → `Peliculas` / `Series`. Perfil por defecto «Any» sin calidades de cine; series en emisión, «HD - 720p/1080p».
4. Alta en Radarr/Sonarr por API, con búsqueda si el presupuesto lo permite (si no, queda en cola y lo coge el RSS).
5. Prowlarr (a través del gobernador) → Transmission (etiqueta radarr/sonarr) → importación con hardlinks → aviso a Plex (lo hacen ya Radarr/Sonarr).
6. Bazarr recibe el elemento al sincronizar con Sonarr/Radarr; el Portal fuerza la búsqueda de subtítulos en español por API al llegar el webhook de importación.
7. Aviso al iPhone por Home Assistant (el mismo canal que usa la vigilancia) en disponible o fallido.

## 7. Fases

**Fase 0. Preparación y pruebas (sin tocar producción)**
- Crear el repo (estructura, CI, imagen base).
- Banco de pruebas en un contenedor aparte con copias de las BBDD: migración con pgloader de las cinco SQLite, comprobación de `prowlarrUrl` y del comportamiento con 429.
- Bajar LogLevel de debug a info en las tres *arr (cambio pequeño, necesita tu OK).
- Salida: migración ensayada y medida, riesgos del proxy resueltos.

**Fase 1. PostgreSQL con el stack actual**
- Añadir un servicio postgres al compose actual.
- Migrar por app según su guía: crear bases, arrancar la app contra Postgres para que cree el esquema, parar y volcar datos con pgloader. Orden: Prowlarr, Radarr, Sonarr, Bazarr, Seerr (`DB_TYPE=postgres`).
- Parada estimada: menos de 1 h por la ventana entera (son 125 MB en total; es estimación, se mide en la fase 0).
- Vuelta atrás: las SQLite se quedan intactas; basta con volver a la config anterior (copia en `arr/undo`).
- Salida: requisito de BBDD única cumplido, también para Seerr, antes de escribir código.
- Añadir `pg_dump` a `copia_configs_arr.sh` para que entre en Hetzner.

**Fase 2. Portal de solo lectura**
- PWA con novedades, búsqueda, fichas y estado real vía `postgres_fdw`.
- Convive con Seerr. Salida: lo usas en el móvil para consultar.

**Fase 3. Peticiones, orquestación y gobernador**
- Peticiones con las reglas de raíz y perfil, webhooks, Bazarr, avisos por HA.
- Gobernador Torznab y gestión de límites de Prowlarr desde el Portal.
- Importar de Seerr los 2 usuarios y las 5 peticiones.
- Dos semanas en paralelo; luego Seerr se para (con tu OK) y su base pasa a cuarentena.

**Fase 4. Contenedor único**
- Imagen `arr` con s6 y versiones fijadas, montando las mismas carpetas de config.
- Cambio de compose: 5 servicios → 1 (Tautulli se queda fuera por ser de Plex; si lo quieres dentro, se añade).
- Vuelta atrás: el compose anterior guardado en `arr/undo`.

**Fase 5. Exposición al móvil y endurecimiento**
- Exponer solo el Portal. Recomiendo VPN (Tailscale o WireGuard) antes que publicarlo; si lo publicas, por el proxy inverso de DSM con el certificado actual y login obligatorio. Nunca las UIs de admin.
- Adaptar `vigilancia_arr.sh` al contenedor único (salud por servicio s6) y añadir aviso si se agota el presupuesto de indexadores.
- Actualizar la nota `ecosistema-arr` de la bóveda.

## 8. Riesgos

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Docker está en «no tocar sin orden» | Cada fase con cambios necesita tu OK | Pido OK explícito en las fases 1, 3 (parar Seerr), 4 y 5 |
| Errores al migrar SQLite → Postgres (tipos, booleanos, fechas) | Datos corruptos o app que no arranca | Ensayo completo en fase 0 con copias; SQLite originales intactas como vuelta atrás |
| Cambios de esquema de las *arr entre versiones | Las vistas del Portal fallan | Versiones fijadas, test de contrato en CI antes de subir versión; plan B leer por API |
| Contenedor único acopla actualizaciones | Una imagen rota para todo | s6, versiones fijadas, imagen anterior etiquetada, compose viejo guardado |
| Respuesta 429 desactiva indexadores en Sonarr/Radarr | Búsquedas que dejan de funcionar | Validar en fase 0; plan B cola en lugar de rechazo |
| RAM justa (3,7 GB libres, swap en uso) | Lentitud o OOM | Postgres con shared_buffers 128 MB (+100-200 MB); Seerr sale (-149 MiB); Portal ~100 MB; LogLevel info. Balance aproximado neutro; medir en fase 2 |
| Volumen JBOD sin redundancia | Pérdida de BBDD si falla un disco | pg_dump diario dentro de la copia Hetzner existente |
| Exposición a Internet | Las API keys de las *arr dan control total | Solo se expone el Portal, mejor por VPN |
| Clave de TMDB | Hace falta una propia para el Portal | La pones tú (ECO no escribe tokens) |
| Fullsync de Prowlarr pisa cambios manuales de indexadores en Sonarr/Radarr | Configuración perdida | Toda la config de indexadores, solo en Prowlarr/Portal |

## 9. Decisiones abiertas

1. Contenedor único (lo que pides, recomendado) o compose de 6 servicios.
2. Exposición: VPN (recomendado) o publicación HTTPS.
3. Login: usuarios locales del Portal o login con Plex como Seerr.
4. ¿Tautulli dentro del contenedor o fuera con Plex?
