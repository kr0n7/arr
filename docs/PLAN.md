# Plan v2: ecosistema ARR propio (rehacer, no integrar)

Fecha: 15-12-2026. Estado: propuesta, sin implementar.
Decisiones de Javi: contenedor único; login con usuario y contraseña más API con tokens; huella de Prowlarr por defecto y perfil `usuario` elegible por indexador; uso en local con opción de exponerlo más adelante (VPN si hace falta); rehacer en lugar de integrar; Tautulli fuera; ecosistema automático; misma huella ante los indexadores.

## 1. Resumen

Una app propia, **Eco ARR**, que sustituye a Seerr, Sonarr, Radarr, Prowlarr y Bazarr. Va en un único contenedor con una única base PostgreSQL. Transmission (paquete DSM) y Plex se quedan como están.

La razón de rehacer no es estética: los fallos que tienes vienen de cómo están cosidas esas apps entre sí, y no se arreglan configurando (ver el punto 2). Para que el rehacer sea viable, el alcance se limita a **tu caso real**: 2 indexadores, 1 cliente (Transmission), Plex, español, unas 300 obras. Nada de usenet, listas, multiusuario complejo ni decenas de clientes.

## 2. Por qué falla la búsqueda hoy (verificado)

1. **Dos catálogos distintos.** Seerr y Radarr usan TMDB. Sonarr usa TVDB (su servidor de metadatos, Skyhook). Al pedir una serie, Seerr tiene que traducir el id de TMDB a TVDB; si TMDB no tiene ese enlace o lo tiene mal, la petición falla o cae en otra serie. Prueba en tu NAS: las 4 series de Nostalgia (El Inspector, El lagarto Juancho, La banda de Mozart, Los Aurones) llevaban `{tmdb-N}` en la carpeta y Sonarr lo tomó como TVDB (nota `ecosistema-arr`, 13-12-2026).
2. **Títulos en inglés frente a trackers en español.** Sonarr y Radarr buscan por el título de su catálogo (inglés u original) y el parser espera nombres de release de la scene inglesa. PuntoTorrent solo admite búsqueda por texto (`q`, sin ids), así que una búsqueda con el título inglés de una serie española no encuentra nada. La propia definición de PuntoTorrent en Prowlarr añade a mano sufijos como `1080p.Spanish-PuntoTorrent` al título para que el parser de Sonarr/Radarr lo entienda ([definición](https://github.com/Prowlarr/Indexers/blob/master/definitions/v11/puntotorrent.yml)): es un parche al problema.
3. **Seerr está configurado en inglés y sin región** (locale `en`, sin región de descubrimiento). Parte del problema de búsqueda en español de Seerr es eso, pero el punto 1 y el 2 no se arreglan cambiando el idioma.
4. **Numeración distinta** entre TMDB y TVDB en anime y algunas series antiguas (caso pendiente de Ranma ½).

Cómo lo resuelve Eco ARR:
- **Un solo catálogo: TMDB**, para películas y series, en es-ES con título original, títulos alternativos y traducciones guardados como alias. Los ids de IMDb y TVDB se guardan solo como datos externos para los indexadores que los acepten. Las carpetas `{tmdb-N}` que ya tienes encajan sin traducir nada.
- **Búsqueda por indexador según lo que admite**: HD-Olimpo por `tmdbId` (+ temporada y episodio), que su API acepta ([definición](https://github.com/Prowlarr/Indexers/blob/master/definitions/v11/hdolimpo-api.yml)); PuntoTorrent por texto, probando título en español, luego original, luego alias, con normalización (tildes, artículos, puntuación).
- **Parser de releases pensado para español**: reconoce `Castellano`, `Dual`, `VOSE`, `MicroHD`, `BDRemux`, y los sufijos de cada tracker, en lugar de depender de la scene inglesa. El emparejamiento compara contra todos los alias y el año, no contra un único título.
- **Numeración**: orden de emisión de TMDB por defecto y, por serie, orden alternativo con los «episode groups» de TMDB (absoluto para anime cuando haga falta).

## 3. Huella ante los indexadores

**Qué ven hoy los trackers** (por las definiciones y el código de Prowlarr):
- HD-Olimpo: peticiones a su API oficial (`/api/torrents/filter`, UNIT3D) con tu token en la cabecera `Authorization: Bearer`. Es el canal que el propio tracker ofrece para automatizar.
- PuntoTorrent: un login con formulario (`index.php?page=login`, usuario y contraseña), cookie de sesión, y búsquedas en `index.php?page=torrents&search=...` leyendo el HTML.
- En ambos, el User-Agent por defecto de Prowlarr, que se identifica a sí mismo: `Prowlarr/<versión> (<sistema>)` ([código](https://github.com/Prowlarr/Prowlarr/blob/develop/src/NzbDrone.Common/Http/UserAgentBuilder.cs)). Es decir, hoy ya te presentas como herramienta automática, no como navegador.
- Ritmo: RSS cada 30 min más búsquedas, desde la IP pública de tu casa, con un máximo de 300 consultas y 10 grabs al día por indexador.
- Los announces los hace Transmission, no Prowlarr. Esa parte (la lista de clientes permitidos, que es lo que más se vigila en trackers privados) no cambia.

**¿Pueden bloquear una app nueva?** Técnicamente sí. Un tracker puede filtrar por User-Agent, por patrón y volumen de peticiones, por IP o revocando el token. Si lo harían depende de sus normas, que no puedo leer desde aquí (son privadas). Antes de la fase 3, revisa en las normas o el FAQ de cada uno qué dicen de Prowlarr, Jackett o bots.

**Cómo se diferencia la conexión de la app de tu login normal:**
- Por API (HD-Olimpo): sin ambigüedad. El token identifica uso automatizado y el tracker lo permite y lo puede limitar.
- Por web (PuntoTorrent): la cookie es la misma que la de tu navegador. Lo que distingue a la app es el resto: el User-Agent, cabeceras que un navegador sí manda (Accept-Language, Referer, sec-ch-ua), que no descarga CSS, JS ni imágenes, que no ejecuta JavaScript, el ritmo exacto cada 30 min, y la huella TLS del cliente HTTP (la de .NET no es la de Chrome). Un sitio con detección básica solo mira User-Agent y volumen.

**Propuesta:** mantener la huella actual tal cual, sin hacerse pasar por navegador.
- Mismas peticiones que las definiciones de Prowlarr (rutas, parámetros, login, descarga del .torrent), mismo User-Agent de Prowlarr, mismo ritmo de RSS y mismos límites.
- No imitar un navegador: cambiaría la huella de golpe y, si lo detectan, se lee peor que una herramienta que se identifica.
- Diferencia que no se puede igualar del todo: la huella TLS si la app no usa .NET. En sitios sin Cloudflare ni detección avanzada es irrelevante; en la fase 0 se comprueba si alguno usa ese tipo de protección.
- Fase 0: capturar el tráfico real de Prowlarr con un proxy de pruebas (Prowlarr admite proxy por indexador) y comparar petición a petición con la app nueva antes de que toque los trackers.
- Un test de CI avisa si cambian las definiciones de esos dos trackers en el repo de Prowlarr, para replicar el cambio.

**Perfil de huella por indexador (decidido por Javi).** Cada indexador lleva un perfil elegible desde la web:
- `automatismo` (por defecto): idéntico a Prowlarr, como arriba. Es el de HD-Olimpo y PuntoTorrent.
- `usuario`: para trackers que no admiten Prowlarr. Cabeceras de navegador configurables (User-Agent y Accept-Language del navegador que uses tú, Referer de la propia web), sesión con la cookie de tu login y un ritmo más conservador que el del automatismo: sin RSS fijo cada 30 min, intervalos con margen y límites diarios más bajos.
- Límite honesto: este perfil solo cambia cabeceras y ritmo. No ejecuta JavaScript, no descarga recursos de la página, no iguala la huella TLS de un navegador ni resuelve captchas o Cloudflare. Un tracker con detección básica no lo distingue; uno con detección seria, sí. Si el tracker prohíbe herramientas automáticas, usarlo va contra sus normas y el riesgo es el baneo de la cuenta. La decisión es tuya en cada indexador, y la web lo marca claramente.

**UnionFansub (caso real).** Bloquea Prowlarr con un 403. Su administrador explica que lo bloqueó por su forma de indexar, abusiva por volumen («cientos conectados todo el tiempo»), y que otra herramienta que no lo sea no supondría problema. Por eso para UnionFansub el perfil no debe disfrazarse de navegador: debe ser **un cliente propio identificado (`EcoARR/<versión>`) y de bajo impacto**. Sin RSS periódico, solo búsquedas bajo demanda (petición o episodio nuevo), caché de resultados, un límite diario bajo y un intervalo mínimo amplio entre consultas. Así cumple lo que pide el tracker y no depende de pasar desapercibido. Lo implementa el hilo «Construir indexadores y descargas».

## 4. Arquitectura

```
Móvil / PC (PWA) ──▶ Eco ARR :8080 (un contenedor)
                     ├─ web: descubrir, buscar, pedir, estado, admin
                     ├─ catálogo: TMDB es-ES + alias
                     ├─ indexadores: HD-Olimpo (API), PuntoTorrent (web) + gobernador de límites
                     ├─ decisión: parser español, calidad, tamaño, idioma
                     ├─ descargas: Transmission RPC (DSM) ──▶ /volume1/plex/downloads
                     ├─ importación: hardlinks a Peliculas / Series / Anime, aviso a Plex
                     ├─ subtítulos: proveedores + detección de subs internos (ffprobe)
                     ├─ planificador: RSS, episodios nuevos, reintentos, limpieza
                     └─ PostgreSQL (una base)
```

- **Contenedor único** con s6-overlay: procesos `postgres`, `app` (API + planificador) y `worker` (búsquedas, importación, subtítulos). Imagen construida en GitHub Actions desde kr0n7/arr y publicada en ghcr.io.
- **Stack**: Python 3.13 + FastAPI en el backend, por las librerías que ahorran años: `guessit` (parser de releases, base para el parser español), `subliminal` (proveedores de subtítulos, el mismo núcleo que usa Bazarr), `httpx` y `selectolax` (indexadores). Frontend SvelteKit compilado a estático y servido por el backend. PostgreSQL 17.
- **RAM**: hoy las 5 apps suman ~1,06 GiB. Estimación (no medida) para Eco ARR: 300-500 MB con Postgres incluido. Se mide en la fase 2.
- **Acceso (decidido)**: login simple con usuario y contraseña (argon2, sesión con cookie, límite de intentos, roles admin/usuario). Exponerlo luego es configurar el proxy inverso de DSM con el certificado actual, sin rehacer nada.
- **API desde el día 1**: toda la web usa la misma API REST (FastAPI publica OpenAPI en `/api/docs`), así lo que hace la web se puede hacer por script, desde Home Assistant o desde ECO. Autenticación por API con **tokens personales**: se crean y revocan desde la web, se guardan solo como hash, llevan nombre, ámbito (lectura, peticiones, admin) y caducidad opcional, y se envían como `Authorization: Bearer`. Webhooks salientes opcionales (disponible, fallo) para integraciones.
- **Secretos** (token TMDB, token HD-Olimpo, usuario de PuntoTorrent, cuenta de OpenSubtitles.com, Transmission, Plex) en un fichero de secretos montado en el contenedor, fuera de la BBDD y de la bóveda. Los escribes tú.

## 5. Modelo de datos (una base, esquemas por módulo)

- `catalogo.obra` (tmdb_id, tipo, título es, título original, año, estado TMDB, ids externos, vigilada, raíz, perfil, orden de episodios).
- `catalogo.alias` (obra, título normalizado, idioma, origen).
- `catalogo.temporada`, `catalogo.episodio` (número, absoluto, fecha de emisión, vigilado).
- `biblioteca.fichero` (obra/episodio, ruta, tamaño, calidad, idiomas de audio y subs detectados, hash de inodo para hardlinks).
- `acceso.usuario` (nombre, hash argon2, rol, activo), `acceso.token` (usuario, nombre, hash, ámbito, caducidad, último uso), `acceso.sesion`.
- `peticiones.peticion` (estado pendiente/aprobada/buscando/descargando/disponible/fallida), `peticiones.peticion_temporada`.
- `indexadores.indexador` (tipo, ajustes no secretos, perfil de huella automatismo/usuario, cabeceras propias, activo), `indexadores.presupuesto` (ventana, máx. consultas, máx. grabs, intervalo mínimo), `indexadores.llamada` (fecha, tipo, origen rss/búsqueda/petición, resultado, latencia).
- `decision.release` (resultados vistos, título, parseo, puntuación, motivo de rechazo), `decision.perfil` (calidades permitidas, tamaño máx. por minuto, idioma requerido).
- `descargas.descarga` (hash, indexador, release, estado, ratio y tiempo de seed, carpeta).
- `subtitulos.subtitulo` (fichero, idioma, proveedor, puntuación, externo/interno).
- `sistema.evento` (historial y auditoría), `sistema.ajuste`.

El requisito de «misma BBDD» se cumple sin trucos: peticiones, catálogo, indexadores y descargas viven en la misma base.

## 6. Automatización

- **Películas**: petición → búsqueda inmediata (si hay presupuesto) → si no aparece, queda vigilada y la coge el RSS.
- **Series**: calendario de emisión desde TMDB; al salir un episodio, espera la ventana configurada y busca; el RSS cubre el resto.
- **Decisión** con tus reglas actuales: sin CAM/TS/WORKPRINT ni BR-DISK; 100 MB/min en películas y 130 en series; «Any» para Nostalgia y antiguas; 720p/1080p para series en emisión; sin mejoras automáticas; preferencia por audio castellano.
- **Importación**: hardlink desde `downloads` a la biblioteca con tus rutas y nombres actuales, y aviso a Plex por API. Packs y recopilaciones (el caso de Pixar Short Films): importación manual desde la web en vez de bloquearse.
- **Seed**: no se borra un torrent hasta cumplir ratio o tiempo mínimo por tracker (los trackers privados penalizan el hit and run). Etiquetas `ecoarr` en Transmission; lo `manual` no se toca.
- **Subtítulos**: si el fichero no tiene audio ni subs en español (ffprobe), busca en OpenSubtitles.com (20 descargas/día de tu cuenta), Gestdown y YIFY, y reintenta con espera creciente.
- **Avisos** al iPhone por Home Assistant: disponible, fallo, presupuesto agotado, disco < 300 GB.

## 7. Migración de los datos actuales

Implementado en `python -m ecoarr.importar`: uso y detalle en [IMPORTAR.md](IMPORTAR.md).

- **Sonarr y Radarr** (SQLite): obras, rutas, estado de vigilancia y ficheros. Paso de TVDB a TMDB con `/find` de TMDB; donde la carpeta ya tiene `{tmdb-N}`, manda la carpeta. Los episodios se rehacen desde TMDB y se emparejan con los ficheros por temporada y episodio. Sale un informe de lo que no casa (anime, Ranma ½) para que lo revises.
- **Prowlarr**: los 2 indexadores, sus ajustes y límites (300/10 al día). Las credenciales van al fichero de secretos.
- **Bazarr**: no hace falta su BBDD; se reescanea el disco (subs externos e internos).
- **Seerr**: 2 usuarios y 5 peticiones.
- **Transmission**: los torrents en curso se adoptan por hash con el historial de Sonarr/Radarr.
- **Pruebas sin tocar los trackers**: el motor de decisión se valida contra el historial real de releases de Sonarr/Radarr (lo que se buscó, lo que se cogió, lo que se rechazó), sin hacer ni una consulta nueva. Una ejecución en paralelo contra los trackers duplicaría la huella y el consumo de límites, así que no la propongo.

## 8. Fases

**Fase 0. Base y verificación** (sin tocar producción)
Repo y CI, imagen base. Captura del tráfico real de Prowlarr a los dos trackers en un contenedor de pruebas. Comprobar si algún tracker usa Cloudflare o similar. Tú revisas las normas de los trackers sobre herramientas automáticas.

**Fase 1. Catálogo y búsqueda** (solo lectura)
TMDB es-ES con alias, importador de Sonarr/Radarr con informe de emparejamiento, web de descubrir y buscar con el estado real de tu biblioteca. Aquí ya se ve resuelta la búsqueda en español.

**Fase 2. Indexadores y decisión** (sin descargar)
Adaptadores HD-Olimpo y PuntoTorrent idénticos a Prowlarr, gobernador de límites y parser español. Validación offline con el historial. Primera consulta real solo cuando la captura de la fase 0 coincida petición a petición.

**Fase 3. Descargas, importación y subtítulos**
Transmission, hardlinks, Plex, seed, subtítulos. Prueba de punta a punta con una película.

**Fase 4. Peticiones y automatización completa**
Peticiones, calendario, RSS, avisos. Importar usuarios y peticiones de Seerr (los usuarios, con contraseña nueva).

**Fase 5. Cambio**
Con tu OK: parar Seerr, Sonarr, Radarr, Prowlarr y Bazarr (sus configs y BBDD a `arr/undo` y luego a cuarentena), Eco ARR toma el control. Vuelta atrás: arrancar el compose viejo, que sigue intacto. Actualizar `vigilancia_arr.sh`, la copia (pg_dump dentro de la copia a Hetzner) y la nota `ecosistema-arr`.

**Fase 6. Exposición** (cuando quieras)
Proxy inverso de DSM con HTTPS, o VPN.

## 9. Riesgos

| Riesgo | Mitigación |
|---|---|
| Alcance: rehacer 5 apps es mucho trabajo | Alcance cerrado a tu caso; librerías maduras (guessit, subliminal); se entrega por fases usables |
| Bloqueo o baneo de cuenta en un tracker | Huella idéntica, captura y comparación antes de la primera consulta, mismos límites, revisar normas |
| Cambian las definiciones o la web de PuntoTorrent | Test de CI contra el repo de Prowlarr; alerta si el login o el HTML dejan de casar |
| Emparejamiento TMDB incorrecto al migrar | Informe de revisión; la carpeta `{tmdb-N}` manda; nada se mueve en disco al migrar |
| Hit and run por borrar torrents antes de tiempo | Reglas de seed por tracker; no se borra nada sin cumplirlas |
| Docker está en «no tocar sin orden» | OK tuyo en la fase 5 y en cualquier cambio del compose |
| Volumen JBOD sin redundancia | pg_dump diario dentro de la copia a Hetzner |
| Perder funciones que hoy das por hechas | Lista de comprobación en la fase 5 con todo lo que hace hoy el stack (nota `ecosistema-arr`) |

## 10. Decisiones abiertas

1. ¿Quieres poder pedir música o libros en el futuro? Hoy lo dejo fuera.
