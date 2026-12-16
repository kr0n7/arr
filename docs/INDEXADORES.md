# Indexadores, límites y decisión

Un indexador es un tracker torrent donde Sparrow busca releases. Se gestionan en **Cuenta › Indexadores** o por API (`/api/v1/indexadores`). Las credenciales van en el fichero de secretos, en la sección que indiques en la ficha del indexador.

## Tipos

| Tipo | Para | Credenciales |
|---|---|---|
| API (UNIT3D) | Trackers con la API de UNIT3D | `token` |
| Web con plantilla (`manual`) | Cualquier tracker HTML: la plantilla dice cómo entrar, buscar y leer la tabla de resultados | `usuario` + `password`, o `cookie` |
| Predefinidos | Algunos trackers web con plantilla incluida, listos para dar de alta | `usuario` + `password` |

La lista de tipos disponibles, con la URL, las claves de secretos, el perfil y el presupuesto propuestos, sale en la GUI al añadir y en `GET /api/v1/indexadores/tipos`.

### Plantilla de un indexador web

Va en `ajustes.plantilla` (JSON). Es un subconjunto de las definiciones Cardigann, en español:

| Bloque | Qué define |
|---|---|
| `login` | `modo`: `ninguno`, `cookie` (pegada en secretos), `post` (envía los campos) o `formulario` (lee el formulario y sus campos ocultos y lo envía); `ruta`, `campos` con `{usuario}` y `{password}`, `selector_error` y `prueba` (ruta y selector que indica sesión válida) |
| `busqueda` | `ruta`, `metodo`, `parametros` en orden (con `{texto}`), posición de las categorías, filtros de texto y si añadir `S01E02` |
| `categorias` | Cómo van en la URL (`repetir` o `unir` con separador) e ids por tipo de obra (`pelicula`, `serie`) |
| `filas` | Selector CSS de cada resultado |
| `titulo`, `descarga`, `detalles`, `tamano`, `seeders`, `leechers`, `grabs`, `categoria`, `fecha` | Selector CSS, atributo, reemplazos, regex o parámetro de URL de cada campo |
| `factor_descarga`, `factor_subida` | Freeleech según qué selector exista en la fila |
| `ritmo` | `rss` (si participa en la ronda de RSS), `cache_minutos`, `max_paginas` |

La plantilla se valida al guardar. Las cookies de sesión se guardan en `/data/sesiones/<id>.json` (0600, 30 días), no en la base. Si la sesión caduca se hace un único relogin; si una cookie pegada a mano caduca, se avisa y no se reintenta.

## Límite de peticiones (presupuestos)

Cada indexador tiene uno o varios presupuestos:

| Campo | Significado |
|---|---|
| `ventana_segundos` | Ventana deslizante (p. ej. 86400 = un día) |
| `max_consultas` | Búsquedas máximas en la ventana (vacío = sin límite) |
| `max_grabs` | Descargas de `.torrent` máximas en la ventana |
| `intervalo_min_segundos` | Pausa mínima entre dos peticiones al mismo indexador |

Garantías:

- Toda petición de red a un indexador (login, búsqueda, RSS, descarga, prueba) pasa por el gobernador, que **reserva el hueco antes de salir**. Una petición que se cuelga también cuenta.
- Sin presupuesto no hay petición: el trabajo se reprograma para el momento en que vuelve a haber hueco (`libre_desde`).
- El bloqueo es de PostgreSQL, así que vale aunque haya varios procesos.
- Además: **presupuesto global** opcional que suma todos los indexadores y **pausa global** (ajustes `indexadores.presupuesto_global` e `indexadores.pausa_global`).
- Cada llamada queda registrada (tipo, origen, resultado, código HTTP, latencia): `GET /api/v1/indexadores/{id}/llamadas`. El uso actual de cada ventana sale en la GUI y en `GET /api/v1/indexadores/{id}/presupuestos`.

Ahorro de consultas: los indexadores por API buscan por id de TMDB; los web, por título en español y, solo si no aparece la obra, por título original o alias (máx. 2 variantes). Una temporada se busca una vez para el pack y todos sus episodios. El RSS no consulta nada si no hay peticiones pendientes.

```bash
# Uso actual
curl -H "Authorization: Bearer $TOKEN" http://servidor:8080/api/v1/indexadores/1/presupuestos
# Cambiar el límite (admin): 300 consultas y 10 descargas al día, 2 s entre peticiones
curl -X PUT -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '[{"ventana_segundos":86400,"max_consultas":300,"max_grabs":10,"intervalo_min_segundos":2}]' \
  http://servidor:8080/api/v1/indexadores/1/presupuestos
```

## Perfiles de huella

Cómo se presenta Sparrow ante cada indexador (`perfil_huella`):

| Perfil | Para | Qué envía | Presupuesto propuesto |
|---|---|---|---|
| `automatismo` | Trackers que admiten automatismos tipo Prowlarr | Lo mismo que Prowlarr: su User-Agent (ajuste `indexadores.prowlarr_user_agent`), `Accept-Encoding: gzip, br`, HTTP/2 si lo hay, mismas rutas y orden de parámetros | 300 consultas y 10 descargas al día, 2 s |
| `identificado` | Sitios que aceptan herramientas que se identifican y van despacio | `User-Agent: Sparrow/<versión> (+bajo demanda)` (sustituible con las cabeceras del indexador), sin RSS, solo búsquedas de peticiones, caché | 30 consultas y 5 descargas al día, 30 s + hasta 5 s aleatorios |
| `usuario` | Sitios que piden aspecto de navegador | `User-Agent` y `Accept-Language` que indiques (obligatorios), `Accept` de navegador, `Referer` de la propia web | 60 consultas y 5 descargas al día, 20 s + hasta 25 s aleatorios |

El perfil `usuario` no ejecuta JavaScript, no iguala la huella TLS de un navegador ni resuelve captchas. Respeta siempre las normas de cada sitio.

## Numeración oficial

Las peticiones y la biblioteca usan la numeración de TMDB; los trackers publican con la oficial. En series con mapa de temporadas ([CATALOGO.md](CATALOGO.md#temporadas-oficiales)):

- **Consulta**: los episodios pendientes se agrupan por temporada oficial y se busca esa.
- **Decisión**: el release se traduce a TMDB antes de evaluarlo; «S03E06» (oficial), «S01E54» (TMDB) y el absoluto «- 54» casan con el mismo episodio, y un pack de temporada oficial equivale a sus episodios TMDB.
- **Importación**: el fichero se casa en TMDB y se nombra en la numeración oficial (`Season 03/…S03E06`).

## Decisión

Rechaza:

- CAM, TS, TC, WORKPRINT y BR-DISK; releases sin seeders.
- Emparejamiento con la obra < 0,85; año a más de ±1 en películas; otra temporada o episodio.
- Calidad fuera del perfil; más de 100 MB/min en películas o 130 en series (o lo que diga el perfil).
- Sin audio en castellano si el perfil lo exige (idioma desconocido se admite: muchos trackers lo omiten).

Puntúa: resolución, fuente, castellano (+25), dual, proper/repack, seeders, freeleech y calidad del emparejamiento. Todos los candidatos se guardan con su puntuación o el motivo del rechazo, para poder revisar por qué se eligió uno.

## Probar un indexador

El botón **Probar** (`POST /api/v1/indexadores/{id}/probar`) hace login y una búsqueda vacía, dentro del presupuesto, y deja el resultado en los eventos.
