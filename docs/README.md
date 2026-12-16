# docs

| Documento | Contenido |
|---|---|
| [PLAN.md](PLAN.md) | Plan v2: por qué rehacer, huella ante los indexadores, arquitectura, migración de datos, fases y riesgos |
| [API.md](API.md) | Contrato del núcleo: convenciones, autenticación y tokens, endpoints, modelo de datos, cola, gobernador, secretos, variables y contenedor |
| [CATALOGO.md](CATALOGO.md) | Catálogo TMDB es-ES, búsqueda en español, temporadas oficiales (TVDB), endpoints `/catalogo`, parser de releases |
| [IMPORTAR.md](IMPORTAR.md) | `python -m ecoarr.importar`: migración desde Sonarr, Radarr, Prowlarr y Seerr, idempotente y con `--simular` |
| [INDEXADORES.md](INDEXADORES.md) | Flujo de búsqueda a descarga, perfiles de huella, autenticación, plantillas, decisión y pendientes antes de la primera consulta real |

Visión general e instalación: [README raíz](../README.md). Regla: un cambio de contrato se documenta aquí en el mismo PR que lo implementa.
