"""Bucle del worker: toma trabajos, los ejecuta con concurrencia limitada, planifica periódicos."""
import asyncio
import logging
import signal

import asyncpg

from sparrow.config import ajustes
from sparrow.db import fabrica
from sparrow.jobs import cola, registro

log = logging.getLogger("sparrow.worker")


class Worker:
    def __init__(self, concurrencia: int = 4, sondeo: float = 5.0):
        self.concurrencia = concurrencia
        self.sondeo = sondeo
        self._despertar = asyncio.Event()
        self._parar = asyncio.Event()
        self._tareas: set[asyncio.Task] = set()

    def parar(self) -> None:
        self._parar.set()
        self._despertar.set()

    async def _escuchar(self) -> asyncpg.Connection | None:
        dsn = ajustes().bd_url.replace("postgresql+asyncpg://", "postgresql://")
        try:
            con = await asyncpg.connect(dsn)
            await con.add_listener(cola.CANAL, lambda *_: self._despertar.set())
            return con
        except Exception:  # noqa: BLE001
            log.warning("LISTEN no disponible; solo sondeo cada %ss", self.sondeo)
            return None

    async def una_pasada(self) -> int:
        """Lanza tantos trabajos como huecos haya. Devuelve cuántos tomó."""
        f = fabrica()
        tomados = 0
        while len(self._tareas) < self.concurrencia and not self._parar.is_set():
            async with f() as s:
                t = await cola.tomar(s, registro.tipos())
            if t is None:
                break
            tomados += 1
            tarea = asyncio.create_task(cola.ejecutar(f, t))
            self._tareas.add(tarea)
            tarea.add_done_callback(lambda x: (self._tareas.discard(x), self._despertar.set()))
        return tomados

    async def correr(self) -> None:
        registro.cargar_modulos()
        log.info("worker listo; tipos: %s", ", ".join(registro.tipos()))
        con = await self._escuchar()
        f = fabrica()
        ultima_planificacion = 0.0
        bucle = asyncio.get_running_loop()
        try:
            while not self._parar.is_set():
                if bucle.time() - ultima_planificacion > 60:
                    async with f() as s:
                        await cola.recuperar_huerfanos(s)
                        await cola.planificar_periodicos(s)
                    ultima_planificacion = bucle.time()
                await self.una_pasada()
                self._despertar.clear()
                try:
                    await asyncio.wait_for(self._despertar.wait(), timeout=self.sondeo)
                except TimeoutError:
                    pass
        finally:
            if self._tareas:
                await asyncio.wait(self._tareas, timeout=30)
            if con is not None:
                await con.close()


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    w = Worker()
    bucle = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        bucle.add_signal_handler(sig, w.parar)
    await w.correr()
