# Sparrow · API, modelo de datos, cola y gobernador

Referencia de la API REST (v1) y de las piezas internas que la sostienen. La documentación interactiva, siempre al día, está en `/api/docs` de cada instalación.

## 1. Convenciones

- Base: `/api/v1`. OpenAPI en `/api/openapi.json`, documentación interactiva en `/api/docs`.
- JSON en `snake_case`, identificadores en español sin tildes (`anio`, `peticion`).
- Fechas en ISO 8601 con zona (UTC).
- Ids: enteros (`bigint`). La obra se identifica por `id` interno; `tmdb_id` + `tipo` es único.
- Listados paginados: `?limite=50&desplazamiento=0` (máx. 200). Respuesta:
  `{"items": [...], "total": 123, "limite": 50, "desplazamiento": 0}`.
- Errores: código HTTP + `{"detail": "texto", "codigo": "slug_estable"}`.
  Códigos usados: `no_autenticado` (401), `sin_permiso` (403), `no_encontrado` (404),
  `conflicto` (409), `validacion` (422), `demasiados_intentos` (429), `presupuesto_agotado` (429).

## 2. Autenticación

Dos vías, ambas resuelven a un usuario y un ámbito efectivo.

### 2.1 Sesión (la GUI)

- `POST /api/v1/auth/login` `{"usuario": "...", "password": "..."}` → 200 con el usuario y cookie `sparrow_sesion` (HttpOnly, SameSite=Lax, `Secure` si `SPARROW_COOKIE_SECURE=1`). Caduca a los 30 días sin uso.
- Límite de intentos: 5 fallos por usuario+IP en 15 min → 429 `demasiados_intentos`.
- **CSRF**: toda petición que modifica (POST/PUT/PATCH/DELETE) autenticada por cookie debe llevar la cabecera `X-Requested-With: sparrow`. Sin ella → 403. Con token Bearer no hace falta.
- `POST /api/v1/auth/logout` borra la sesión.
- `GET /api/v1/auth/yo` → usuario actual + `ambito` efectivo.
- `GET /api/v1/auth/estado` (público) → `{"configurado": bool}`. `false` si no hay ningún usuario.
- `POST /api/v1/auth/setup` (público, solo si `configurado=false`) `{"usuario","password"}` → crea el primer admin e inicia sesión.
- `POST /api/v1/auth/password` `{"actual","nueva"}` → cambia la contraseña propia y cierra el resto de sesiones.
- Contraseñas: argon2id, mínimo 8 caracteres.

### 2.2 Token API (scripts y otras herramientas)

- Cabecera `Authorization: Bearer spw_<prefijo>_<secreto>`.
- Se crean en `POST /api/v1/tokens` `{"nombre","ambito","caduca_en"?: fecha|null}`; la respuesta trae `token` en claro **una sola vez**. Se guarda solo `prefijo` + SHA-256 del secreto.
- `GET /api/v1/tokens` (los propios; admin puede `?todos=true`), `DELETE /api/v1/tokens/{id}` revoca.
- Se registra `ultimo_uso`. Caducado o revocado → 401.

### 2.3 Ámbitos y roles

Jerarquía: `admin` ⊃ `peticiones` ⊃ `lectura`.

| Ámbito | Permite |
|---|---|
| `lectura` | Todo `GET` excepto usuarios y ajustes de sistema |
| `peticiones` | `lectura` + crear/cancelar peticiones propias, añadir obras desde peticiones |
| `admin` | Todo: usuarios, indexadores, ajustes, aprobar peticiones, trabajos manuales |

Rol de usuario: `admin` o `usuario`. Sesión de `admin` → ámbito `admin`; de `usuario` → `peticiones`.
Un token no puede tener más ámbito que su dueño (usuario normal → máx. `peticiones`).
Si el rol del dueño baja, el ámbito efectivo del token se recorta al del rol.

## 3. Endpoints

`[L]` lectura, `[P]` peticiones, `[A]` admin, `[·]` público.

### Sistema
- `GET /api/v1/sistema/salud` `[·]` → `{"estado":"ok","bd":true,"version":"..."}`.
- `GET /api/v1/sistema/eventos` `[L]` paginado, filtros `tipo`, `obra_id`, más recientes primero.
- `GET /api/v1/sistema/ajustes` `[A]` (los guardados), `GET /api/v1/sistema/ajustes/{clave}` `[A]` → `{"clave","valor","defecto"}` (valor efectivo; `defecto: true` si no hay guardado), `PUT /api/v1/sistema/ajustes/{clave}` `[A]` `{"valor": <json>}`. `importacion.raices` se valida (rutas absolutas; `pelicula` y `serie` obligatorias). Claves en [CONFIGURACION.md](CONFIGURACION.md#ajustes).

### Usuarios `[A]`
- `GET /usuarios`, `POST /usuarios` `{"usuario","password","rol"}`, `GET/PATCH/DELETE /usuarios/{id}` (`PATCH`: `rol`, `activo`, `password`). No se puede borrar ni degradar al último admin.

### Obras (biblioteca vigilada)
- `GET /obras` `[L]` filtros `tipo` (`pelicula`|`serie`), `vigilada`, `q` (busca en título y alias).
- `GET /obras/{id}` `[L]` con alias.
- `POST /obras` `[A]` `{"tmdb_id","tipo","vigilada"?,"raiz"?,"perfil_id"?}` → crea la obra con datos mínimos y encola `catalogo.actualizar_obra`. 409 si ya existe.
- `PATCH /obras/{id}` `[A]` (`vigilada`, `raiz`, `perfil_id`, `orden_episodios`), `DELETE /obras/{id}` `[A]` (no toca disco).
- `GET /obras/{id}/temporadas` `[L]` con episodios.

### Catálogo TMDB
- `/api/v1/catalogo/*` (búsqueda, novedades, fichas, mapa de temporadas). Ámbito `[L]`. Detalle en [CATALOGO.md](CATALOGO.md#api-apiv1catalogo-ámbito-lectura).

### Peticiones
- `GET /peticiones` `[L]` (usuario no admin: solo las suyas) filtro `estado`, más recientes primero.
- Cada petición embebe `obra` (ObraOut completa: id, tmdb_id, tipo, titulo, anio, poster, raiz…), `usuario` (nombre), `temporadas` (`[]` = serie completa o película) y `episodios` (`[{"temporada","numero"}]` en numeración TMDB; una temporada que aparece aquí se limita a esos episodios).
- `POST /peticiones` `[P]` `{"tmdb_id","tipo","temporadas"?: [int],"episodios"?: [{"temporada","numero"}]}` (numeración TMDB) → crea la obra si no existe (vigilada) y la petición. Lo pedido queda vigilado; en una serie nueva solo se vigila lo pedido. Si el usuario es admin o `SPARROW_AUTOAPROBAR=1`, nace `aprobada` y se encola `peticiones.procesar`. 409 si ya hay una petición activa para esa obra.
- `GET /peticiones/{id}` `[L]`, `DELETE /peticiones/{id}` `[P]` (propia y no terminada; admin cualquiera).
- `POST /peticiones/{id}/aprobar` `[A]`, `POST /peticiones/{id}/rechazar` `[A]` `{"motivo"?}`.
- Estados: `pendiente` → `aprobada` → `buscando` → `descargando` → `disponible`; o `rechazada` / `fallida`.

### Indexadores
- `GET /indexadores` `[L]`, `GET /indexadores/{id}` `[L]`.
- `GET /indexadores/tipos` `[L]` → tipos que se pueden dar de alta (`tipo, nombre, url_base, secreto_ref, claves, secreto_presente`). Las credenciales siguen en el fichero de secretos (solo lectura), no en la base.
- `POST /indexadores` `[A]`, `PATCH /indexadores/{id}` `[A]`, `DELETE /indexadores/{id}` `[A]`.
- `GET /indexadores/{id}/presupuestos` `[L]` → presupuestos con uso actual: `[{"id","ventana_segundos","max_consultas","max_grabs","intervalo_min_segundos","usado_consultas","usado_grabs","libre_desde"}]`.
- `PUT /indexadores/{id}/presupuestos` `[A]` → reemplaza la lista.
- `GET /indexadores/{id}/llamadas` `[L]` (historial del gobernador).
- `POST /indexadores/{id}/probar` `[A]` → encola `indexadores.probar` y devuelve el trabajo.

### Clientes de descarga
- `GET /clientes` `[L]` → lista por prioridad. `GET /clientes/{id}` `[L]`.
- `GET /clientes/tipos` `[L]` → `[{"tipo","nombre","url_ejemplo","claves","secreto_ref","secreto_presente"}]` (`transmission`, `qbittorrent`).
- `POST /clientes` `[A]` `{"nombre","tipo","url","secreto_ref"?,"ajustes"?,"prioridad"?,"activo"?}`; `ajustes`: `{"usuario"?,"carpeta"?,"categorias"?: {"pelicula"|"serie": {"carpeta"?,"etiqueta"?}},"mapeo_rutas"?: {"remota","local"}}`. 409 si el nombre existe.
- `PATCH /clientes/{id}` `[A]` (cualquier campo; `ajustes` se reemplaza entero), `DELETE /clientes/{id}` `[A]`.
- `POST /clientes/{id}/probar` `[A]` → `{"ok","version","detalle"}` (síncrono; relee el fichero de secretos).
- Respuesta: los campos más `secreto_presente`, `creado`, `actualizado`. Recibe las descargas nuevas el activo de menor prioridad.

### Descargas
- `GET /descargas` `[L]` filtro `estado`, `obra_id`. `GET /descargas/{id}` `[L]`.
- `DELETE /descargas/{id}` `[A]` (solo el registro; el torrent se quita del cliente al cumplir el seed).

### Trabajos (cola)
- `GET /trabajos` `[L]` filtros `estado`, `tipo`. `GET /trabajos/{id}` `[L]`.
- `POST /trabajos` `[A]` `{"tipo","payload"?: {},"programado_para"?}` → encola uno manual (solo tipos registrados).
- `POST /trabajos/{id}/reintentar` `[A]`, `POST /trabajos/{id}/cancelar` `[A]`.
- `GET /trabajos/tipos` `[L]` → tipos registrados y periódicos.

## 4. Modelo de datos (PostgreSQL, un esquema por módulo)

Una sola base. Tablas en `backend/sparrow/models/`. Migraciones Alembic en `backend/migrations/`: una migración nueva se encadena a la última; nunca se edita una publicada.

**acceso**
- `usuario`: id, usuario (único), password_hash, rol (`admin`|`usuario`), activo, creado, actualizado.
- `sesion`: id, usuario_id, token_hash (único), creada, ultimo_uso, caduca, ip, user_agent.
- `token`: id, usuario_id, nombre, prefijo (único), secreto_hash, ambito, caduca (null = nunca), ultimo_uso, revocado, creado.
- `intento_login`: id, usuario, ip, ok, fecha.

**catalogo**
- `obra`: id, tmdb_id, tipo (`pelicula`|`serie`) [único tmdb_id+tipo], titulo, titulo_original, anio, estado_tmdb, resumen, poster, fondo, idioma_original, ids_externos (jsonb: `imdb`, `tvdb`), vigilada, raiz, anime (animación japonesa según TMDB), perfil_id → decision.perfil, mapa_temporadas (jsonb), orden_episodios (`emision`|`absoluto`|`grupo:<id>`), actualizado_tmdb, creado, actualizado.
- `alias`: id, obra_id, titulo, titulo_normalizado (índice), idioma, origen (`tmdb_titulo`|`tmdb_original`|`tmdb_alternativo`|`tmdb_traduccion`|`manual`).
- `temporada`: id, obra_id, numero [único obra+numero], nombre, fecha_emision, vigilada.
- `episodio`: id, temporada_id, obra_id, numero, numero_absoluto, titulo, fecha_emision, vigilado [único temporada+numero].

**peticiones**
- `peticion`: id, obra_id, usuario_id, estado, motivo, creada, actualizada, aprobada_por, aprobada_en.
- `peticion_temporada`: peticion_id, numero.
- `peticion_episodio`: peticion_id, temporada, numero (episodios sueltos, numeración TMDB).

**decision**
- `perfil`: id, nombre (único), calidades (jsonb lista), max_mb_minuto, idioma_requerido, preferir_castellano, permitir_mejoras.
- `release`: id, indexador_id, obra_id, episodio_id, titulo, guid, url_descarga, tamano, seeders, publicado, parseo (jsonb), puntuacion, rechazo (texto o null), visto.

**indexadores**
- `indexador`: id, nombre (único), tipo (clave del adaptador; ver `GET /indexadores/tipos`), url_base, ajustes (jsonb, nada secreto), secreto_ref (clave en el fichero de secretos), perfil_huella (`automatismo`|`usuario`|`identificado`), cabeceras (jsonb, solo perfil usuario), prioridad, activo, creado, actualizado.
- `presupuesto`: id, indexador_id, ventana_segundos, max_consultas (null = sin límite), max_grabs (null = sin límite), intervalo_min_segundos.
- `llamada`: id, indexador_id, tipo (`consulta`|`grab`|`rss`|`login`|`prueba`), origen (`rss`|`busqueda`|`peticion`|`manual`), fecha, resultado (`ok`|`error`|`bloqueado`|`pendiente`), codigo_http, latencia_ms, detalle.
  `rss` y `login` cuentan como consulta.

**descargas**
- `cliente`: id, nombre (único), tipo (`transmission`|`qbittorrent`), url, secreto_ref, ajustes (jsonb: usuario, carpeta, categorias, mapeo_rutas; nada secreto), prioridad, activo, creado, actualizado.
- `descarga`: id, hash (único), obra_id, episodio_id, indexador_id, release_id, cliente_id (null = el cliente por defecto), nombre, estado (`encolada`|`descargando`|`sembrando`|`importada`|`fallida`|`eliminada`), carpeta, progreso (0-1), tamano (bytes), velocidad_bps, eta_segundos, ratio, segundos_seed, etiqueta, propia (false = torrent que ya existía, duplicado o adoptado: nunca se quita ni se borran sus datos), creado, actualizado.

**biblioteca**
- `fichero`: id, obra_id, episodio_id, descarga_id, ruta (única), tamano, calidad, duracion_seg, audio (jsonb, idiomas), subs (jsonb, idiomas internos), dispositivo (st_dev), inodo (st_ino), creado, actualizado.

**subtitulos**
- `subtitulo`: id, fichero_id, idioma, tipo (`externo`|`interno`), proveedor, puntuacion, ruta, forzado, creado.

**sistema**
- `trabajo`: ver §5.
- `evento`: id, tipo, nivel (`info`|`aviso`|`error`), mensaje, obra_id, datos (jsonb), fecha.
- `ajuste`: clave (pk), valor (jsonb), actualizado.

## 5. Cola de trabajos

Cola en PostgreSQL (`sistema.trabajo`, `FOR UPDATE SKIP LOCKED` + `LISTEN/NOTIFY sparrow_trabajos`), sin Redis. La procesa el proceso `worker` (`python -m sparrow.worker`).

Campos: id, tipo, payload (jsonb), estado (`pendiente`|`en_curso`|`hecho`|`fallido`|`cancelado`), prioridad (menor = antes), intentos, max_intentos (3), programado_para, clave_unica (si hay otro pendiente/en curso con la misma clave no se duplica), creado, iniciado, terminado, error, resultado (jsonb).
Reintento con espera exponencial (30 s · 4^intento). Un trabajo `en_curso` más de 30 min se considera huérfano y vuelve a `pendiente`.

Registrar un tipo (en el módulo que lo implementa):

```python
from sparrow.jobs import trabajo, periodico, encolar, Contexto

@trabajo("catalogo.actualizar_obra")
async def actualizar_obra(ctx: Contexto, payload: dict) -> dict | None:
    async with ctx.sesion() as s:          # AsyncSession; commit lo haces tú
        ...
    return {"ok": True}                    # se guarda en resultado

@periodico("indexadores.rss", cada_segundos=1800)   # el planificador lo encola con clave_unica
async def rss(ctx: Contexto, payload: dict): ...

# desde un endpoint o desde otro trabajo:
await encolar(sesion, "peticiones.procesar", {"peticion_id": 5}, clave_unica="peticion:5")
```

Para que el worker cargue tu módulo, añade su ruta a `MODULOS_TRABAJOS` en `backend/sparrow/jobs/registro.py`.
Lanzar `sparrow.jobs.ErrorDefinitivo` marca el trabajo `fallido` sin reintentar; `sparrow.indexadores.gobernador.PresupuestoAgotado` lo reprograma para `libre_desde`.

Tipos registrados: ver [FUNCIONAMIENTO.md](FUNCIONAMIENTO.md#trabajos).

| Tipo | Payload |
|---|---|
| `catalogo.actualizar_obra` | `{"obra_id"}` |
| `peticiones.procesar` | `{"peticion_id"}` |
| `indexadores.buscar_obra` | `{"obra_id", "temporadas"?: [int]}` |
| `indexadores.probar` | `{"indexador_id"}` |
| `subtitulos.buscar` | `{"fichero_id"}` |

## 6. Gobernador de peticiones a indexadores

Todo acceso de red a un indexador pasa por el gobernador. Sin excepción (es lo que garantiza el máximo de peticiones).

```python
from sparrow.indexadores.gobernador import reservar, PresupuestoAgotado

async with reservar(sesion, indexador_id, tipo="consulta", origen="busqueda") as llamada:
    r = await cliente.get(...)
    llamada.codigo_http = r.status_code     # opcional
    # si sale con excepción → resultado "error"; si no → "ok". Latencia automática.
```

- Comprueba todos los `presupuesto` del indexador: nº de llamadas en la ventana deslizante (`consulta`/`rss`/`login`/`prueba` cuentan contra `max_consultas`, `grab` contra `max_grabs`) e `intervalo_min_segundos` desde la última llamada.
- Serializa por indexador con `pg_advisory_xact_lock`, así dos procesos no pueden pasarse del límite a la vez.
- Si falta intervalo mínimo y la espera es ≤ `espera_max` (por defecto 60 s), espera; si no, lanza `PresupuestoAgotado(libre_desde=datetime)`.
- La llamada queda registrada (`indexadores.llamada`) antes de salir a la red: una petición que se cuelga también cuenta.
- `indexador.activo = false` → `PresupuestoAgotado` inmediato.
- Ajustes globales en `sistema.ajuste`:
  - `indexadores.pausa_global` (true/false): corta todo.
  - `indexadores.presupuesto_global` `{"ventana_segundos","max_consultas","max_grabs","intervalo_min_segundos"}`: límite sumando todos los indexadores, comprobado con un advisory lock global además del de cada indexador.
- El jitter aleatorio del perfil `usuario` lo pone el adaptador antes de `reservar()`.

Presupuesto por defecto al crear un indexador sin presupuestos (`gobernador.PRESUPUESTO_DEFECTO`):
- `automatismo`: 1 día, 300 consultas, 10 grabs, 2 s de intervalo.
- `usuario`: 1 día, 60 consultas, 5 grabs, 20 s de intervalo.
- `identificado` (se identifica como `Sparrow/<versión>`, sin RSS): 1 día, 30 consultas, 5 grabs, 30 s de intervalo.

## 7. Secretos

Fichero TOML montado en el contenedor (`SPARROW_SECRETOS`, por defecto `/run/secrets/sparrow.toml`), fuera de la base. Secciones: [CONFIGURACION.md](CONFIGURACION.md#fichero-de-secretos).

Acceso desde el código: `from sparrow.secretos import secreto; secreto("mi_tracker.token")` (lanza `KeyError` si falta). `indexador.secreto_ref` y `cliente.secreto_ref` apuntan a una sección.

## 8. Configuración

Variables de entorno: [CONFIGURACION.md](CONFIGURACION.md#variables-de-entorno).

## 9. Estructura del código

```
backend/sparrow/
  main.py            app FastAPI; monta /api/v1 y la GUI estática
  config.py db.py secretos.py ajustes_app.py
  models/ schemas/   tablas (SQLAlchemy) y modelos de la API (Pydantic)
  auth/              contraseñas, sesiones, tokens, dependencias de ámbito
  api/v1/            routers (lista en ROUTERS de api/v1/__init__.py)
  jobs/              cola, registro, worker, planificador
  catalogo/          TMDB, TVDB, búsqueda, alias, parser, numeración
  indexadores/       gobernador, huella, adaptadores, plantillas, RSS
  decision/          selección de releases
  descargas/         clientes de descarga, seguimiento, importación, Plex, seed
  subtitulos/        búsqueda de subtítulos
  importar/          migración desde Sonarr, Radarr, Prowlarr y Seerr
backend/migrations/  Alembic
backend/tests/       pytest (PostgreSQL real, sin red)
web/                 GUI; se compila a estático y se copia a /app/web
```

Dependencias de ámbito en un router:

```python
from sparrow.auth.deps import requiere, Actor   # Actor: usuario + ambito + via ("sesion"|"token")
from sparrow.db import get_sesion

@router.get("/ejemplo")
async def ejemplo(actor: Actor = Depends(requiere("lectura")), s = Depends(get_sesion)): ...
```

## 10. Contenedor

Una imagen (`Dockerfile` en la raíz), tres procesos bajo s6-overlay: `postgres` (17, solo socket unix `/run/postgresql`, sin TCP), `app` (uvicorn, puerto 8080) y `worker`. Volumen `/data`. Al arrancar, el servicio `migrar` crea rol y base si faltan y aplica `alembic upgrade head` antes de levantar `app` y `worker`.
La GUI se compila en un stage de Node si existe `web/package.json` (`npm run build`, salida `web/build/`) y se copia a `/app/web`. El backend sirve `/_app/*` y los ficheros estáticos, y cae a `index.html` para el resto de rutas que no empiezan por `/api/`.
Ejemplo de despliegue: [`compose.example.yaml`](../compose.example.yaml).
