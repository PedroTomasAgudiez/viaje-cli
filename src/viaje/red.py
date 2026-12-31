"""Acceso a red, caché local y límites de peticiones a servicios públicos."""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx

from . import REPOSITORIO, __version__
from .errores import ErrorSinRed
from .formato import escribir_bytes_atomico, escribir_json_atomico

TTL_GEOCODIFICACION = 90 * 24 * 3600
TTL_RUTAS = 30 * 24 * 3600
TTL_TESELAS = 30 * 24 * 3600

URL_TESELAS_POR_DEFECTO = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
URL_NOMINATIM_POR_DEFECTO = "https://nominatim.openstreetmap.org"
OSRM_POR_DEFECTO = {
    "coche": "https://router.project-osrm.org",
    "a_pie": "https://routing.openstreetmap.de/routed-foot",
    "bici": "https://routing.openstreetmap.de/routed-bike",
}

USER_AGENT_POR_DEFECTO = f"viaje-cli/{__version__} (+{REPOSITORIO})"


def directorio_cache_por_defecto() -> Path:
    personalizado = os.environ.get("VIAJE_CACHE_DIR")
    if personalizado:
        return Path(personalizado).expanduser()
    return Path.home() / ".cache" / "viaje"


def _float_env(nombre: str, defecto: float) -> float:
    valor = os.environ.get(nombre)
    if valor is None:
        return defecto
    try:
        return float(valor)
    except ValueError:
        return defecto


@dataclass
class Ajustes:
    """Configuración de red y caché, tomada del entorno salvo que se indique otra cosa."""

    cache_dir: Path
    user_agent: str
    sin_red: bool = False
    timeout: float = 20.0
    tile_url: str = URL_TESELAS_POR_DEFECTO
    nominatim_url: str = URL_NOMINATIM_POR_DEFECTO
    osrm_urls: dict[str, str] | None = None
    espera_nominatim: float = 1.1
    espera_osrm: float = 0.25
    espera_teselas: float = 0.12
    espera_reintento_tesela: float = 0.6

    @classmethod
    def desde_entorno(cls, *, sin_red: bool = False) -> "Ajustes":
        variables_osrm = {
            "coche": ("VIAJE_OSRM_COCHE",),
            "a_pie": ("VIAJE_OSRM_PIE", "VIAJE_OSRM_A_PIE"),
            "bici": ("VIAJE_OSRM_BICI",),
        }
        urls = {}
        for perfil, defecto in OSRM_POR_DEFECTO.items():
            valor = None
            for variable in variables_osrm[perfil]:
                if os.environ.get(variable):
                    valor = os.environ[variable]
                    break
            urls[perfil] = (valor or defecto).rstrip("/")
        tile_url = os.environ.get("VIAJE_TILE_URL", URL_TESELAS_POR_DEFECTO)
        nominatim = os.environ.get("VIAJE_NOMINATIM_URL", URL_NOMINATIM_POR_DEFECTO).rstrip("/")
        return cls(
            cache_dir=directorio_cache_por_defecto(),
            user_agent=os.environ.get("VIAJE_USER_AGENT", USER_AGENT_POR_DEFECTO),
            sin_red=sin_red,
            timeout=_float_env("VIAJE_TIMEOUT", 20.0),
            tile_url=tile_url,
            nominatim_url=nominatim,
            osrm_urls=urls,
            espera_nominatim=_float_env("VIAJE_ESPERA_NOMINATIM", 1.1),
            espera_osrm=_float_env("VIAJE_ESPERA_OSRM", 0.25),
            espera_teselas=_float_env("VIAJE_ESPERA_TESELAS", 0.12),
            espera_reintento_tesela=_float_env("VIAJE_ESPERA_REINTENTO_TESELA", 0.6),
        )

    def con_sin_red(self, sin_red: bool) -> "Ajustes":
        return replace(self, sin_red=bool(sin_red))


class ServicioRed:
    """Cliente HTTP con caché local, modo sin conexión y turnos de espera."""

    def __init__(
        self,
        ajustes: Ajustes | None = None,
        *,
        cliente: httpx.Client | None = None,
        sin_red: bool | None = None,
    ) -> None:
        self.ajustes = ajustes or Ajustes.desde_entorno()
        if sin_red is not None:
            self.ajustes = self.ajustes.con_sin_red(sin_red)
        self._cliente = cliente
        self._propio = cliente is None
        self._turnos_memoria: dict[str, float] = {}
        self._candado = threading.Lock()
        self._candado_cliente = threading.Lock()

    def __enter__(self) -> "ServicioRed":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.cerrar()

    def cerrar(self) -> None:
        if self._propio and self._cliente is not None:
            self._cliente.close()
            self._cliente = None

    def _cliente_http(self) -> httpx.Client:
        if self._cliente is None:
            with self._candado_cliente:
                if self._cliente is None:
                    self._cliente = httpx.Client(
                        headers={
                            "User-Agent": self.ajustes.user_agent,
                            "Accept-Language": "es,es-ES;q=0.9,en;q=0.5",
                        },
                        timeout=self.ajustes.timeout,
                        follow_redirects=True,
                    )
        return self._cliente

    def get(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        if self.ajustes.sin_red:
            raise ErrorSinRed()
        return self._cliente_http().get(url, params=params, headers=headers)

    # ------------------------------------------------------------------ caché
    def _ruta_cache(self, clave: str) -> Path:
        # Validamos la clave de forma léxica y evitamos Path.resolve() sobre el hijo:
        # en Windows, resolver una ruta que otro hilo acaba de crear puede devolver
        # el prefijo extendido \\?\ y romper la comprobación de pertenencia.
        base = self.ajustes.cache_dir.expanduser().resolve()
        relativa = Path(clave)
        if relativa.is_absolute() or any(parte in ("..", "") for parte in relativa.parts):
            raise ValueError("Clave de caché no válida.")
        ruta = base.joinpath(*relativa.parts)
        if ruta != base and not ruta.is_relative_to(base):
            raise ValueError("Clave de caché no válida.")
        return ruta

    def leer_cache(self, clave: str, ttl_s: float | None) -> Any | None:
        ruta = self._ruta_cache(clave)
        if not ruta.is_file():
            return None
        try:
            with ruta.open("r", encoding="utf-8") as archivo:
                paquete = json.load(archivo)
            guardado = float(paquete["guardado"])
            if ttl_s is not None and time.time() - guardado > ttl_s:
                return None
            return paquete["datos"]
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            return None

    def guardar_cache(self, clave: str, datos: Any) -> None:
        paquete = {"guardado": time.time(), "datos": datos}
        escribir_json_atomico(self._ruta_cache(clave), paquete)

    # ------------------------------------------------------------- teselas
    def _clave_tesela(self, z: int, x: int, y: int) -> str:
        import hashlib

        huella = hashlib.sha1(self.ajustes.tile_url.encode("utf-8")).hexdigest()[:10]
        return f"teselas/{huella}/{z}/{x}/{y}.png"

    def leer_tesela(self, z: int, x: int, y: int, ttl_s: float = TTL_TESELAS) -> bytes | None:
        ruta = self._ruta_cache(self._clave_tesela(z, x, y))
        if not ruta.is_file():
            return None
        try:
            if ttl_s is not None and time.time() - ruta.stat().st_mtime > ttl_s:
                return None
            datos = ruta.read_bytes()
            return datos or None
        except OSError:
            return None

    def guardar_tesela(self, z: int, x: int, y: int, datos: bytes) -> None:
        escribir_bytes_atomico(self._ruta_cache(self._clave_tesela(z, x, y)), datos)

    # ------------------------------------------------------------- turnos
    def reservar_turno_persistente(self, nombre: str, espera_s: float) -> None:
        """Respeta una espera mínima entre peticiones incluso entre ejecuciones distintas."""
        if espera_s <= 0:
            return
        ruta = self._ruta_cache(f"turnos/{nombre}.txt")
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ahora = time.time()
        ultimo = 0.0
        try:
            ultimo = float(ruta.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            pass
        restante = espera_s - (ahora - ultimo)
        if restante > 0:
            time.sleep(restante)
            ahora = time.time()
        try:
            ruta.write_text(f"{ahora:.6f}", encoding="utf-8")
        except OSError:
            pass

    def esperar_turno_memoria(self, clave: str, espera_s: float) -> None:
        """Espera mínima entre peticiones dentro del mismo proceso."""
        if espera_s <= 0:
            return
        with self._candado:
            ahora = time.monotonic()
            ultimo = self._turnos_memoria.get(clave, 0.0)
            restante = espera_s - (ahora - ultimo)
            if restante > 0:
                time.sleep(restante)
                ahora = time.monotonic()
            self._turnos_memoria[clave] = ahora
