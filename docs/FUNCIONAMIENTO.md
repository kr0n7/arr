# Cómo funciona

## Arquitectura

```
                      ┌─────────────────── contenedor sparrow (s6-overlay) ───────────────────┐
 navegador ──HTTP──▶  │  app (uvicorn :8080)                       worker                     │
 scripts   ──Bearer─▶ │   ├─ /api/v1  API REST (FastAPI)            ├─ cola de trabajos        │
                      │   └─ /        GUI estática (SvelteKit)      └─ tareas periódicas       │
                      │            │                                        │                  │
                      │            └──────── PostgreSQL 17 (socket unix) ───┘                  │
                      │                      /data/postgres                                    │
                      └────────────────────────────────────────────────────────────────────────┘
                              │                     │                         │
                   TMDB / TVDB (catálogo)    indexadores (siempre      cliente de descargas
                                             vía el gobernador)        · Plex · subtítulos
```

- **Dos procesos, una base.** La API atiende la GUI y los scripts; el worker ejecuta los trabajos. Comparten PostgreSQL. La cola vive en la propia base (`FOR UPDATE SKIP LOCKED` y `LISTEN/NOTIFY`), sin Redis ni brokers.
- **Un esquema por módulo** en la misma base: `acceso`, `catalogo`, `peticiones`, `decision`, `indexadores`, `descargas`, `biblioteca`, `subtitulos`, `sistema`. Peticiones, biblioteca y descargas leen las mismas tablas de obras, temporadas y episodios: no hay una base aparte para las peticiones.
- **Gobernador de indexadores.** Todo acceso de red a un indexador pasa por `reservar()`, que comprueba el presupuesto del indexador (y el global) con un bloqueo de PostgreSQL y **registra la llamada antes de salir a la red**: una llamada que se cuelga también cuenta. Sin presupuesto no hay petición; el trabajo se reprograma para cuando vuelva a haber hueco.
- **Secretos fuera de la base**, en un TOML de solo lectura.
- **Supervisión** con s6-overlay: `init-datos` → `postgres` → `migrar` → `app` y `worker`. Si un servicio cae, se reinicia; si falla el arranque, el contenedor se para para que Docker lo reinicie.

## Flujo de una petición

```
 1 petición ──▶ 2 aprobación ──▶ 3 búsqueda ──▶ 4 decisión ──▶ 5 cliente de descargas
                                     ▲                                    │
                                     └──── RSS cada 30 min ◀──────────────┤
 9 disponible ◀── 8 subtítulos ◀── 7 importación ◀── 6 seguimiento ◀─────┘
                                                        │
                                               10 seed cumplido → se quita del cliente
```

1. **Petición.** Desde la ficha de una obra se pide la película, temporadas o episodios sueltos (numeración TMDB). Si la obra no está en la base se crea desde TMDB. Lo pedido queda **vigilado**.
2. **Aprobación.** Las de un administrador (o con `SPARROW_AUTOAPROBAR=1`) nacen aprobadas; las demás esperan a un admin. Al aprobar se encola `peticiones.procesar`.
3. **Búsqueda** en cada indexador activo, por prioridad, siempre dentro de su presupuesto:
   - Indexadores por API: una consulta por id de TMDB (más temporada).
   - Indexadores web: título en español y, solo si no aparece la obra, título original o alias (máx. 2 variantes).
   - Una temporada se busca una vez y de esos resultados se elige el pack o cada episodio.
   - En series con mapa de temporadas, se busca por la **temporada oficial** que usan los trackers.
4. **Decisión.** Cada release se analiza con el parser propio (calidad, fuente, idiomas, temporada, episodios), se empareja con la obra (título y alias, año, temporada y episodio) y se pasa por las reglas: formatos rechazados, seeders, perfil de calidad, MB por minuto, castellano. Se guardan todos los candidatos con su puntuación o el motivo de rechazo.
5. **Envío** del `.torrent` o magnet al cliente de descargas activo de menor prioridad, a la carpeta y con la etiqueta del tipo de obra, más la etiqueta `sparrow`. Si el torrent ya estaba en el cliente, se adopta como **ajeno**: se sigue, pero nunca se quita.
6. **Seguimiento** (`descargas.seguimiento`, cada 60 s): progreso, ratio y tiempo de seed de cada descarga en su cliente. Si el torrent desaparece o da error, la descarga se marca fallida.
7. **Importación** al terminar: se traduce la ruta del cliente con su mapeo y se crea un **enlace duro** de cada vídeo en la carpeta de la biblioteca, con el formato de nombre configurado (`Titulo (Año) {tmdb-N}/…`, `Season NN/… - SNNENN`). Los vídeos y subtítulos externos se reconocen; las muestras se ignoran. El torrent sigue sembrando desde la carpeta de descargas sin ocupar espacio extra. Si hay varios vídeos que no se pueden casar, queda pendiente de importación manual con un evento.
8. **Subtítulos** (`subtitulos.buscar`): se sondea el fichero (ffprobe); si no tiene audio ni subtítulos en castellano, se buscan en los proveedores configurados y se guardan junto al vídeo.
9. **Disponible**: cuando todo lo pedido tiene fichero, la petición pasa a disponible. Opcionalmente se avisa a Plex de la carpeta.
10. **Seed**: cuando la descarga cumple la regla de seed (ratio o tiempo; el indexador puede exigir más), se quita del cliente. Los datos solo se borran si están en una carpeta de descarga y todos los vídeos tienen enlace en la biblioteca; si no, se quita el torrent y se dejan los ficheros, con un aviso.

Lo que no se encuentra queda en **buscando**: la ronda de RSS (`indexadores.rss`, cada 30 min) revisa lo último publicado en los indexadores que lo admiten, **sin consumir nada si no hay peticiones pendientes**.

## Estados

| Petición | Significado |
|---|---|
| `pendiente` | Esperando aprobación |
| `aprobada` | Aprobada, aún sin buscar |
| `buscando` | Buscada al menos una vez sin éxito completo; la sigue el RSS |
| `descargando` | Hay descargas en curso |
| `disponible` | Todo lo pedido está en la biblioteca |
| `rechazada` / `fallida` | Rechazada por un admin / error definitivo |

| Obra en la GUI | Significado |
|---|---|
| `no_disponible` | No está ni se sigue |
| `vigilado` | Se sigue (p. ej. importado), sin petición activa |
| `pedido` | Hay una petición activa |
| `descargando` | Hay descargas en curso |
| `parcial` | Parte de lo emitido y vigilado tiene fichero |
| `disponible` | Todo lo emitido y vigilado tiene fichero |

| Descarga | Significado |
|---|---|
| `encolada` → `descargando` → `sembrando` → `importada` → `eliminada` | Ciclo normal |
| `fallida` | El torrent desapareció o dio error |

## Trabajos

| Trabajo | Cuándo | Qué hace |
|---|---|---|
| `peticiones.procesar` | Al aprobar | Búsqueda, decisión y envío |
| `indexadores.buscar_obra` | Manual (API) | Lo mismo para una obra vigilada |
| `indexadores.probar` | Botón «Probar» | Login y una búsqueda vacía en un indexador |
| `indexadores.rss` | Cada 30 min | Lo último de cada indexador contra lo que sigue buscando |
| `catalogo.actualizar_obra` | Al crear una obra | Ficha, alias, temporadas, episodios y mapa de temporadas desde TMDB/TVDB |
| `descargas.seguimiento` | Cada 60 s | Progreso, importación y seed en cada cliente de descargas |
| `subtitulos.buscar` | Tras importar | Subtítulos en castellano si faltan |
| `sistema.limpieza` | Cada 6 h | Borra sesiones caducadas, intentos de login (7 días), registro de llamadas a indexadores (90 días) y trabajos terminados (30 días) |

Un trabajo que falla se reintenta con espera creciente; uno que se queda sin presupuesto de indexador se reprograma para cuando haya hueco. Todo queda en `sistema.evento`, visible en la ficha de cada obra.

## Seguridad

- Contraseñas con argon2id, sesiones por cookie HttpOnly y SameSite=Lax con protección CSRF por cabecera, límite de intentos de login por usuario e IP.
- Tokens de API con ámbito (`lectura` ⊂ `peticiones` ⊂ `admin`), guardados solo como hash; un token nunca tiene más permisos que su dueño.
- Credenciales solo en el fichero de secretos; las sesiones de los indexadores web en `/data/sesiones` (0600).
- PostgreSQL solo por socket unix dentro del contenedor.
