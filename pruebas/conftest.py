"""Utilidades compartidas por las pruebas: red simulada, teselas y viajes de ejemplo."""

from __future__ import annotations

import os
import re
from io import BytesIO
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest
from PIL import Image, ImageDraw

from viaje.red import OSRM_POR_DEFECTO, Ajustes, ServicioRed

LUGARES: dict[str, tuple[float, float]] = {
    "Alhambra, Granada, España": (37.176055, -3.588110),
    "Mirador de San Nicolás, Granada, España": (37.181041, -3.592662),
    "Catedral de Granada, España": (37.176460, -3.599214),
    "Monasterio de San Jerónimo, Granada, España": (37.179174, -3.604618),
    "Parque de las Ciencias, Granada, España": (37.162701, -3.605758),
    "Plaza Nueva, Granada, España": (37.176800, -3.595000),
    "Mirador de San Miguel Alto, Granada, España": (37.183200, -3.587000),
}

_RAIZ = Path(__file__).resolve().parent.parent
EJEMPLO_GRANADA = _RAIZ / "ejemplos" / "granada" / "viaje.yaml"


def _crear_tesela() -> bytes:
    imagen = Image.new("RGB", (256, 256), (238, 236, 228))
    dibujo = ImageDraw.Draw(imagen)
    dibujo.rectangle([0, 118, 255, 136], fill=(250, 248, 240))
    dibujo.rectangle([118, 0, 136, 255], fill=(250, 248, 240))
    dibujo.line([(0, 200), (255, 140)], fill=(212, 205, 190), width=5)
    salida = BytesIO()
    imagen.save(salida, format="PNG")
    return salida.getvalue()


TILE_PNG = _crear_tesela()


class RedSimulada:
    """Simula Nominatim, OSRM y el servidor de teselas con httpx.MockTransport."""

    def __init__(
        self,
        tmp_path: Path,
        *,
        lugares: dict[str, tuple[float, float]] | None = None,
        teselas: bool = True,
        distancia_m: float = 1200.0,
        duracion_s: float = 900.0,
    ) -> None:
        self.tmp_path = tmp_path
        self.lugares = dict(LUGARES if lugares is None else lugares)
        self.teselas_activas = teselas
        self.distancia_m = distancia_m
        self.duracion_s = duracion_s
        self.peticiones: list[str] = []
        self.fallar_nominatim = False
        self.fallar_rutas = False
        self.fallar_teselas = False
        self.ruta_personalizada: Callable[[httpx.Request], httpx.Response | None] | None = None

    @property
    def cache_dir(self) -> Path:
        return self.tmp_path / "cache"

    def ajustes(self, sin_red: bool = False) -> Ajustes:
        return Ajustes(
            cache_dir=self.cache_dir,
            user_agent="viaje-cli-pruebas/0.1",
            sin_red=sin_red,
            timeout=5.0,
            espera_nominatim=0.0,
            espera_osrm=0.0,
            espera_teselas=0.0,
            espera_reintento_tesela=0.0,
            osrm_urls=dict(OSRM_POR_DEFECTO),
        )

    def _nominatim(self, peticion: httpx.Request) -> httpx.Response:
        consulta = peticion.url.params.get("q", "")
        if self.fallar_nominatim:
            return httpx.Response(503, text="servicio no disponible")
        if consulta not in self.lugares:
            return httpx.Response(200, json=[])
        lat, lon = self.lugares[consulta]
        return httpx.Response(
            200,
            json=[{"lat": str(lat), "lon": str(lon), "display_name": f"{consulta} (simulado)"}],
        )

    def _ruta(self, peticion: httpx.Request) -> httpx.Response:
        if self.ruta_personalizada is not None:
            personalizada = self.ruta_personalizada(peticion)
            if personalizada is not None:
                return personalizada
        if self.fallar_rutas:
            return httpx.Response(500, text="error simulado")
        coincidencia = re.search(
            r"/route/v1/[^/]+/(-?[\d.]+),(-?[\d.]+);(-?[\d.]+),(-?[\d.]+)", peticion.url.path
        )
        if not coincidencia:
            return httpx.Response(400, json={"code": "InvalidQuery"})
        lon1, lat1, lon2, lat2 = (float(g) for g in coincidencia.groups())
        lon_media = (lon1 + lon2) / 2 + 0.0006
        lat_media = (lat1 + lat2) / 2 - 0.0004
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "routes": [
                    {
                        "distance": self.distancia_m,
                        "duration": self.duracion_s,
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [lon1, lat1],
                                [lon_media, lat_media],
                                [lon2, lat2],
                            ],
                        },
                    }
                ],
            },
        )

    def handler(self, peticion: httpx.Request) -> httpx.Response:
        url = str(peticion.url)
        self.peticiones.append(url)
        if "nominatim" in url:
            return self._nominatim(peticion)
        if "/route/v1/" in url:
            return self._ruta(peticion)
        if "tile" in url or url.endswith(".png"):
            if self.fallar_teselas or not self.teselas_activas:
                return httpx.Response(503, text="sin teselas")
            return httpx.Response(200, content=TILE_PNG, headers={"content-type": "image/png"})
        return httpx.Response(404, text="no simulado")

    def servicio(self, sin_red: bool = False) -> ServicioRed:
        cliente = httpx.Client(transport=httpx.MockTransport(self.handler))
        return ServicioRed(self.ajustes(sin_red=sin_red), cliente=cliente)

    def contar(self, fragmento: str) -> int:
        return sum(1 for url in self.peticiones if fragmento in url)


@pytest.fixture
def simulador(tmp_path: Path) -> RedSimulada:
    return RedSimulada(tmp_path)


@pytest.fixture
def entorno_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    cache = tmp_path / "cache-entorno"
    monkeypatch.setenv("VIAJE_CACHE_DIR", str(cache))
    monkeypatch.setenv("VIAJE_ESPERA_NOMINATIM", "0")
    monkeypatch.setenv("VIAJE_ESPERA_OSRM", "0")
    monkeypatch.setenv("VIAJE_ESPERA_TESELAS", "0")
    monkeypatch.setenv("VIAJE_ESPERA_REINTENTO_TESELA", "0")
    return cache


def texto_viaje_minimo(
    *,
    titulo: str = "Escapada de prueba",
    perfil: str = "a_pie",
    lugares: tuple[str, ...] = (
        "Alhambra, Granada, España",
        "Mirador de San Nicolás, Granada, España",
        "Catedral de Granada, España",
    ),
    dia_segunda: int | None = None,
) -> str:
    paradas = []
    for indice, consulta in enumerate(lugares, start=1):
        parada = [
            f"  - id: parada-{indice}",
            f'    nombre: "Parada {indice}"',
            f'    consulta: "{consulta}"',
            f"    dia: {dia_segunda if (dia_segunda and indice > 2) else 1}",
            '    llegada: "09:00"',
            '    salida: "10:00"',
            "    notas:",
            f'      - "Nota de la parada {indice}."',
        ]
        paradas.append("\n".join(parada))
    return (
        f"titulo: \"{titulo}\"\n"
        "subtitulo: \"Un fin de semana tranquilo\"\n"
        "zona: \"Granada, España\"\n"
        "fechas:\n  inicio: 2027-05-01\n  fin: 2027-05-02\n"
        f"perfil: {perfil}\n"
        "viajeros: 2\n"
        "paradas:\n" + "\n".join(paradas) + "\n"
        "presupuesto:\n"
        "  - { concepto: \"Entradas\", importe: 10, categoria: \"Entradas\", por_persona: true }\n"
        "  - { concepto: \"Comida\", importe: 35, categoria: \"Comida\" }\n"
        "notas:\n  - \"Llevar calzado cómodo.\"\n"
        "checklist:\n  - \"DNI\"\n  - \"Cargador\"\n"
    )


def escribir_viaje(tmp_path: Path, texto: str, nombre: str = "viaje.yaml") -> Path:
    carpeta = tmp_path / "viaje-prueba"
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / nombre
    ruta.write_text(texto, encoding="utf-8", newline="\n")
    return ruta
