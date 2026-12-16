# Migrar desde Sonarr, Radarr, Prowlarr y Seerr

`python -m sparrow.importar` lleva a la base de Sparrow lo que hay en un stack de varias aplicaciones: Sonarr (v4), Radarr (v5+), Prowlarr (v1+) y Seerr / Overseerr / Jellyseerr. Lee sus bases SQLite **en solo lectura**: no modifica nada del stack anterior, que puede seguir funcionando hasta que decidas apagarlo.

## Preparación

1. Instala Sparrow y arráncalo una vez (crea y migra la base). Pon `[tmdb] token` en secretos.
2. Monta las carpetas de configuración de las apps antiguas en solo lectura, p. ej. en `/importar`:

   ```yaml
       volumes:
         - /ruta/a/las/configs:/importar:ro
   ```

3. Mejor con las apps antiguas **paradas**: sus bases van en modo WAL y, en un volumen de solo lectura, lo que aún esté en el fichero `-wal` no se ve.
4. Si Sonarr y Radarr veían la biblioteca con otra ruta que Sparrow (p. ej. `/data` frente a `/media`), indícalo con `--ruta /data=/media`.

## Ensayo y aplicación

Ensayo (lo hace todo en una transacción y la deshace; no escribe ficheros; sí consulta TMDB):

```bash
docker exec sparrow s6-setuidgid sparrow python -m sparrow.importar \
  --sonarr /importar/sonarr/sonarr.db --radarr /importar/radarr/radarr.db \
  --prowlarr /importar/prowlarr/prowlarr.db --seerr /importar/seerr/db/db.sqlite3 \
  --ruta /data=/media --simular --informe /data/importacion/ensayo.json
```

Revisa el informe y, si cuadra, repite sin `--simular`. Se puede repetir cuantas veces haga falta: no duplica nada.

Se ejecuta como el usuario de la app (`s6-setuidgid sparrow`): PostgreSQL autentica por usuario del sistema.

## Opciones

| Opción | Defecto | Qué hace |
|---|---|---|
| `--sonarr` / `--radarr` / `--prowlarr` / `--seerr` | — | Base SQLite de cada app (al menos una) |
| `--simular` | no | Ensayo: deshace todo al final |
| `--ruta A=B` | sin mapeo | Ruta vista por Sonarr/Radarr = ruta vista por Sparrow. Repetible |
| `--sin-comprobar-disco` | no | Importa ficheros aunque no se vean en disco (por defecto se saltan y se informan) |
| `--secretos-salida` | `/data/importacion/secretos-importados.toml` | Dónde se escriben las credenciales de indexadores y clientes de descarga (0600). Solo añade claves que falten. Si apunta al fichero de secretos real (escribible), lo completa sin tocar lo demás |
| `--credenciales` | `/data/importacion/usuarios.txt` | Contraseñas iniciales de los usuarios creados desde Seerr (0600) |
| `--usuario A=B` | — | Renombra un usuario de Seerr; si `B` ya existe en Sparrow se reutiliza sin tocar su contraseña |
| `--dias-grabs N` | `30` | Adopta las descargas de los últimos N días aún sin importar (0 = ninguna) |
| `--escanear-peliculas [RAIZ]` | — | Recorre la raíz con subcarpetas y registra las películas que Radarr no conoce. Sin valor: la carpeta de películas configurada. Repetible |
| `--refrescar-tmdb` | no | Vuelve a pedir a TMDB las series ya importadas (recalcula el mapa de temporadas) |
| `--informe FICHERO` | — | Informe completo en JSON |

Después de aplicar, copia las credenciales de `secretos-importados.toml` al fichero de secretos real (o usa `--secretos-salida` apuntando a él) y reinicia.

## Qué importa

- **Películas (Radarr)**: una obra por película. TMDB por la carpeta (`{tmdb-N}`) o el `TmdbId` de Radarr. Vigilancia, carpeta de la obra y fichero con calidad, idiomas de audio y subtítulos y duración; tamaño e inodo se leen del disco.
- **Series (Sonarr)**: TMDB por carpeta `{tmdb-N}`, por el id de TVDB (`/find` de TMDB), por el `TmdbId` de Sonarr o por IMDb. Temporadas y episodios se rehacen desde TMDB. Como Sonarr numera como TVDB, cada fichero se casa por: mapa de temporadas oficiales → temporada y episodio si la fecha de emisión cuadra → fecha de emisión (series de cortos) → temporada y episodio → número absoluto. Lo que no casa se importa sin episodio y sale en el informe. Vigilancia de serie, temporadas y episodios.
- **Películas en disco fuera de Radarr** (`--escanear-peliculas`): por `{tmdb-N}` o `[tmdbid-N]` en carpeta o nombre; si no, búsqueda en TMDB por título y año (±1, título con similitud ≥ 0,9). Sin año solo casa si el título coincide exactamente con un único resultado, y sale en «casadas sin año, revisar». Lo demás va al informe, no se adivina.
- **Clientes de descarga (Sonarr/Radarr)**: los Transmission y qBittorrent se dan de alta como clientes de Sparrow (uno por URL), con la categoría y carpeta de Sonarr como «series» y las de Radarr como «películas», y su *Remote Path Mapping* como mapeo de rutas. Usuario y contraseña van a una sección `[cliente_<nombre>]` de secretos.
- **Descargas en curso**: lo que Sonarr/Radarr enviaron y aún no importaron (últimos N días) se adopta como descarga **ajena**: Sparrow la sigue e importa, pero nunca la quita del cliente ni borra sus datos.
- **Indexadores (Prowlarr)**: los tipos que Sparrow soporta se crean con su prioridad, estado, límites (`queryLimit`/`grabLimit`; sin límite → 300/10 al día) y `seedRatio`. Las credenciales van a secretos, nunca a la base ni al informe. El resto se lista como «no soportado» para darlos de alta a mano.
- **Usuarios y peticiones (Seerr)**: usuarios (admin si es el primero o tiene permiso de administración) con contraseña aleatoria, y peticiones con su estado, fecha, quién aprobó y temporadas pedidas.

No hace falta la base de Bazarr: los subtítulos se detectan en disco. Los perfiles de calidad de Sonarr/Radarr no se importan; se usan las reglas de decisión de Sparrow.

## Idempotencia

Cada cosa se busca por su clave antes de crearla: obra (`tmdb_id` + tipo), fichero (ruta), indexador (nombre), cliente (URL), usuario (nombre), petición (obra + usuario), descarga (hash), secreto (sección + clave). La vigilancia de Sonarr/Radarr solo se aplica a las obras que crea esa ejecución, para no pisar cambios hechos después en Sparrow.

## Reprocesar lo que no casó

Repetir la orden vuelve a casar los ficheros sin episodio con las reglas actuales («recasados») y a buscar los vídeos de disco no reconocidos. Con `--refrescar-tmdb` se recalcula además el mapa de temporadas (útil tras añadir la clave de TVDB):

```bash
docker exec sparrow s6-setuidgid sparrow python -m sparrow.importar \
  --sonarr /importar/sonarr/sonarr.db --escanear-peliculas --refrescar-tmdb --dias-grabs 0 \
  --ruta /data=/media --simular --informe /data/importacion/reproceso.json
```

## Informe

Se imprime siempre (y en JSON con `--informe`): recuentos, obras no casadas, ficheros sin episodio TMDB (revisar el mapa de temporadas u `orden_episodios` de esa serie), ficheros que no están en disco, clientes de descarga, indexadores, claves de secretos escritas (sin valores), usuarios, peticiones, descargas adoptadas y avisos (carpetas fuera de las raíces configuradas, ids que no coinciden, varias series que caen en la misma obra…).

## Cambio de sistema

1. Importar con las apps antiguas paradas y revisar el informe.
2. Revisar en Sparrow clientes de descarga, carpetas e indexadores, y probarlos.
3. Dejar las apps antiguas apagadas (sin borrar sus datos) mientras Sparrow toma el control. Volver atrás es arrancarlas de nuevo.
