"""Plantillas predefinidas.

PUNTOTORRENT replica `puntotorrent.yml` (Prowlarr/Indexers v11) y va con perfil
automatismo. UNIONFANSUB parte de `unionfansub.yml` (misma fuente; Prowlarr lo
tiene bloqueado por su carga) y se usa con perfil ecoarr (decisión de Javi):
se identifica como EcoARR, sin RSS, solo bajo demanda, caché
de 12 h. Sus selectores no se han comprobado contra la web real: la primera
prueba la lanza Javi desde la web («Probar») cuando dé el OK.
"""
from __future__ import annotations

from .plantilla import Plantilla

_FILTROS_PUNTOTORRENT = [
    (r"(?i)S(\d+)", r" \1 "),
    (r"(?i)E(\d+)", r" \1 "),
    (r"[\.\-,_\[\]\(\)]+", " "),
]

PUNTOTORRENT = Plantilla.model_validate({
    "nombre": "PuntoTorrent",
    "login": {
        "modo": "post",
        "ruta": "index.php?page=login",
        "campos": {"uid": "{usuario}", "pwd": "{password}"},
        "selector_error": ".lista>span",
        "prueba": {"ruta": "index.php", "selector": 'form[name="jump1"]'},
    },
    "busqueda": {
        "ruta": "index.php",
        "parametros": [
            ["page", "torrents"],
            ["active", "0"],  # 3 si solo freeleech
            ["search", "{texto}"],
            ["order", "3"],
            ["by", "2"],
        ],
        "posicion_categorias": 1,
        "filtros_texto": _FILTROS_PUNTOTORRENT,
    },
    "categorias": {
        "modo": "unir", "clave": "category", "separador": ";", "terminar_con_separador": True,
        "por_tipo": {
            "pelicula": ["40", "48", "33", "109", "56", "147", "139", "57"],
            "serie": ["41", "14", "110", "59", "148", "140", "124"],
            "anime": ["37", "45", "106", "53", "144", "136", "126"],
        },
    },
    "filas": "#mcol .block-content-l table table.lista > tbody > tr:not(:first-child):not(.descripcion)",
    "categoria": {"selector": "td:nth-child(1) a", "atributo": "href", "parametro_url": "category"},
    "titulo": {"selector": "td:nth-child(2)"},
    "detalles": {
        "selector": 'a[href^="download.php"]', "atributo": "href",
        "reemplazos": [["download.php?", "index.php?page=torrent-details&"]],
    },
    "descarga": {"selector": 'a[href^="download.php"]', "atributo": "href"},
    "tamano": {"selector": "td:nth-child(6)"},
    "seeders": {"selector": "td:nth-child(8) a"},
    "leechers": {"selector": "td:nth-child(9) a"},
    "grabs": {"selector": "td:nth-child(10)"},
    "fecha": {"selector": "td:nth-child(5)"},
    "formato_fecha": "%d/%m/%Y",
    "zona_fecha": "+01:00",
    "factor_descarga": {"casos": [['img[src$="golden.gif"]', 0], ['img[src$="silver.gif"]', 0.5]], "defecto": 1},
    "factor_subida": {"casos": [['img[src$="x2.gif"]', 2], ['img[src$="x3.gif"]', 3]], "defecto": 1},
    "ritmo": {"rss": True, "cache_minutos": 0},
})

UNIONFANSUB = Plantilla.model_validate({
    "nombre": "Union Fansub",
    "login": {
        # Usuario y contraseña (secretos: usuario, password). El sitio no da token.
        # Alternativa: modo 'cookie' con la cookie de tu navegador (secretos: cookie).
        "modo": "formulario",
        "ruta": "https://foro.unionfansub.com/member.php?action=login",
        "selector_formulario": 'form[action="member.php"]',
        "campos": {
            "username": "{usuario}", "password": "{password}",
            "action": "do_login", "url": "{url_base}", "remember": "yes",
        },
        "selector_error": 'td:contains("usuario/contraseña inválida")',
        "prueba": {"ruta": "/", "selector": "div#statusbar"},
    },
    "busqueda": {
        "ruta": "browse.php",
        "parametros": [["incldead", "1"], ["sort", "4"], ["type", "desc"], ["search", "{texto}"]],
        "posicion_categorias": 0,
        "texto_episodio": False,  # búsqueda por título; el episodio lo filtra el motor
    },
    "categorias": {
        "modo": "repetir", "clave": "c{id}", "valor": "1",
        "por_tipo": {"pelicula": ["13", "15"], "serie": ["1", "9"], "anime": ["1"]},
    },
    "filas": ".tlist tr:not(:first-child)",
    "categoria": {"selector": "td:nth-child(1) a", "atributo": "href", "parametro_url": "cat"},
    "titulo": {
        "selector": "td:nth-child(2) a",
        "regex": [
            [r"(?i)\b(\d{1,4})([ºª])\b", r"\1"],
            [r"(?i)\b(Temporada|Season) (\d+)\b", r"S\2"],
            [r"(?i)\b(\d+)(st|nd|rd|th) (Season|Temporada)\b", r"S\1"],
        ],
    },
    "titulo_extra": {"selector": "td:nth-child(2) span", "opcional": True},
    "detalles": {"selector": "td:nth-child(2) a", "atributo": "href"},
    "descarga": {
        "selector": "td:nth-child(2) a", "atributo": "href",
        "reemplazos": [["details.php?id=", "download.php?torrent="], ["&hit=", "&aviso="]],
    },
    "tamano": {"selector": "td:nth-last-child(5)"},
    "grabs": {"selector": "td:nth-last-child(4)"},
    "seeders": {"selector": "td:nth-last-child(3)"},
    "leechers": {"selector": "td:nth-last-child(2)"},
    "fecha": {"selector": "td:nth-last-child(6)"},
    "formato_fecha": "hace",
    "ritmo": {"rss": False, "cache_minutos": 720},
})

PREDEFINIDAS = {"puntotorrent": PUNTOTORRENT, "unionfansub": UNIONFANSUB}
