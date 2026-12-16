from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

CODIGOS_POR_ESTADO = {
    400: "peticion_invalida",
    401: "no_autenticado",
    403: "sin_permiso",
    404: "no_encontrado",
    405: "metodo_no_permitido",
    409: "conflicto",
    422: "validacion",
    429: "demasiados_intentos",
}


class ErrorApi(HTTPException):
    def __init__(self, estado: int, detalle: str, codigo: str | None = None, cabeceras: dict | None = None):
        super().__init__(status_code=estado, detail=detalle, headers=cabeceras)
        self.codigo = codigo or CODIGOS_POR_ESTADO.get(estado, "error")


class ErrorServicioExterno(Exception):
    """Fallo de un servicio externo (TMDB, TVDB, tracker...): la API responde 502."""


def no_encontrado(que: str = "recurso") -> ErrorApi:
    return ErrorApi(404, f"{que} no encontrado", "no_encontrado")


def registrar(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def _http(_: Request, exc: HTTPException):
        codigo = getattr(exc, "codigo", None) or CODIGOS_POR_ESTADO.get(exc.status_code, "error")
        return JSONResponse({"detail": exc.detail, "codigo": codigo}, status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(ErrorServicioExterno)
    async def _externo(_: Request, exc: ErrorServicioExterno):
        return JSONResponse({"detail": str(exc), "codigo": "servicio_externo"}, status_code=502)

    from sparrow.secretos import SecretoFaltante

    @app.exception_handler(SecretoFaltante)
    async def _secreto(_: Request, exc: SecretoFaltante):
        return JSONResponse(
            {"detail": f"falta «{exc.clave}» en el fichero de secretos", "codigo": "secreto_faltante"}, status_code=503
        )

    @app.exception_handler(RequestValidationError)
    async def _val(_: Request, exc: RequestValidationError):
        errores = [{"loc": list(e.get("loc", [])), "msg": e.get("msg")} for e in exc.errors()]
        return JSONResponse({"detail": errores, "codigo": "validacion"}, status_code=422)
