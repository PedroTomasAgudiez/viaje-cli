"""Cálculo de rutas entre paradas con servidores compatibles con OSRM."""

from __future__ import annotations

import math
from typing import Any

import httpx

from .errores import ErrorSinRed
from .formato import distancia_haversine_m, sha256_texto
from .red import OSRM_POR_DEFECTO, TTL_RUTAS, ServicioRed

# Los servidores públicos de routing.openstreetmap.de usan «driving» en la ruta
# aunque el perfil real sea a pie o en bicicleta.
_RUTA_OSRM = "driving"

_MENSAJES_OSRM = {
    "NoRoute": "el servicio no encontró una ruta entre ambos puntos",
    "NoSegment": "alguna parada está lejos de una vía transitable",
    "InvalidQuery": "la consulta de ruta no es válida",
    "InvalidValue": "algún parámetro de la ruta no es válido",
    "TooBig": "la ruta es demasiado grande para el servicio",
}

_TOLERANCIA_SIMPLIFICACION_M = 6.0


def _url_base(perfil: str, servicio: ServicioRed) -> str:
    urls = servicio.ajustes.osrm_urls or OSRM_POR_DEFECTO
    return urls.get(perfil, OSRM_POR_DEFECTO[perfil]).rstrip("/")


def _clave_cache(perfil: str, url_base: str, origen: tuple[float, float], destino: tuple[float, float]) -> str:
    lat1, lon1 = origen
    lat2, lon2 = destino
    clave = f"{perfil}|{url_base}|{lat1:.5f},{lon1:.5f};{lat2:.5f},{lon2:.5f}"
    return f"rutas/{sha256_texto(clave)}.json"


def _distancia_punto_segmento(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx = bx - ax
    dy = by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def simplificar_geometria(geometria: list[list[float]], tolerancia_m: float = _TOLERANCIA_SIMPLIFICACION_M) -> list[list[float]]:
    """Simplifica una polilínea [[lat, lon], ...] con Douglas-Peucker."""
    n = len(geometria)
    if n <= 2:
        return [[round(p[0], 6), round(p[1], 6)] for p in geometria]

    lat_media = sum(p[0] for p in geometria) / n
    factor_lat = 111_320.0
    factor_lon = 111_320.0 * max(0.05, abs(math.cos(math.radians(lat_media))))
    puntos = [(p[1] * factor_lon, p[0] * factor_lat) for p in geometria]

    conservar = {0, n - 1}
    pila = [(0, n - 1)]
    while pila:
        inicio, fin = pila.pop()
        if fin <= inicio + 1:
            continue
        ax, ay = puntos[inicio]
        bx, by = puntos[fin]
        max_dist = -1.0
        indice_max = -1
        for i in range(inicio + 1, fin):
            px, py = puntos[i]
            distancia = _distancia_punto_segmento(px, py, ax, ay, bx, by)
            if distancia > max_dist:
                max_dist = distancia
                indice_max = i
        if max_dist > tolerancia_m and indice_max != -1:
            conservar.add(indice_max)
            pila.append((inicio, indice_max))
            pila.append((indice_max, fin))

    return [[round(geometria[i][0], 6), round(geometria[i][1], 6)] for i in sorted(conservar)]


def _resultado_recto(
    origen: tuple[float, float],
    destino: tuple[float, float],
    motivo: str,
) -> dict[str, Any]:
    return {
        "estado": "recto",
        "distancia_m": None,
        "duracion_s": None,
        "geometria": [
            [round(origen[0], 6), round(origen[1], 6)],
            [round(destino[0], 6), round(destino[1], 6)],
        ],
        "aviso": f"No se pudo calcular la ruta: {motivo}. Se usará una línea recta en el mapa.",
        "fuente": "recto",
    }


def calcular_tramo(
    origen: tuple[float, float],
    destino: tuple[float, float],
    perfil: str,
    servicio: ServicioRed,
) -> dict[str, Any]:
    """Calcula un tramo entre dos coordenadas (lat, lon).

    Devuelve un diccionario con estado, distancia_m, duracion_s, geometria,
    aviso y fuente. Si el servicio falla, devuelve un tramo «recto» con aviso
    en lugar de lanzar una excepción.
    """
    lat1, lon1 = origen
    lat2, lon2 = destino

    if distancia_haversine_m(lat1, lon1, lat2, lon2) < 1.0:
        return {
            "estado": "ok",
            "distancia_m": 0.0,
            "duracion_s": 0.0,
            "geometria": [[round(lat1, 6), round(lon1, 6)]],
            "aviso": None,
            "fuente": "local",
        }

    url_base = _url_base(perfil, servicio)
    clave = _clave_cache(perfil, url_base, origen, destino)
    en_cache = servicio.leer_cache(clave, TTL_RUTAS)
    if isinstance(en_cache, dict) and "geometria" in en_cache:
        resultado = dict(en_cache)
        resultado.update({"estado": "ok", "aviso": None, "fuente": "cache"})
        return resultado

    if servicio.ajustes.sin_red:
        return _resultado_recto(
            origen,
            destino,
            "modo sin conexión (--sin-red) y ruta no disponible en caché",
        )

    servicio.esperar_turno_memoria(f"osrm:{perfil}", servicio.ajustes.espera_osrm)
    url = (
        f"{url_base}/route/v1/{_RUTA_OSRM}/"
        f"{lon1:.6f},{lat1:.6f};{lon2:.6f},{lat2:.6f}"
    )
    parametros = {
        "overview": "full",
        "geometries": "geojson",
        "steps": "false",
        "alternatives": "false",
    }
    try:
        respuesta = servicio.get(url, params=parametros)
    except ErrorSinRed:
        return _resultado_recto(origen, destino, "modo sin conexión (--sin-red)")
    except httpx.TimeoutException:
        return _resultado_recto(origen, destino, "tiempo de espera agotado")
    except httpx.RequestError:
        return _resultado_recto(origen, destino, "no se pudo conectar con el servicio de rutas")

    if respuesta.status_code != 200:
        return _resultado_recto(origen, destino, f"el servicio de rutas respondió HTTP {respuesta.status_code}")

    try:
        datos = respuesta.json()
    except ValueError:
        return _resultado_recto(origen, destino, "respuesta no válida del servicio de rutas")

    if not isinstance(datos, dict):
        return _resultado_recto(origen, destino, "respuesta no válida del servicio de rutas")
    codigo = datos.get("code")
    if codigo != "Ok":
        motivo = _MENSAJES_OSRM.get(str(codigo), f"código {codigo or 'desconocido'} del servicio")
        return _resultado_recto(origen, destino, motivo)

    rutas = datos.get("routes")
    if not isinstance(rutas, list) or not rutas:
        return _resultado_recto(origen, destino, "el servicio no devolvió ninguna ruta")

    primera = rutas[0]
    try:
        distancia = float(primera["distance"])
        duracion = float(primera["duration"])
        coordenadas = primera["geometry"]["coordinates"]
    except (KeyError, TypeError, ValueError):
        return _resultado_recto(origen, destino, "la ruta recibida no tiene distancia, duración o trazado válidos")

    if not (math.isfinite(distancia) and math.isfinite(duracion) and distancia >= 0 and duracion >= 0):
        return _resultado_recto(origen, destino, "la ruta recibida tiene valores no válidos")
    if not isinstance(coordenadas, list) or len(coordenadas) < 2:
        return _resultado_recto(origen, destino, "la ruta recibida no tiene suficientes puntos")

    geometria: list[list[float]] = []
    try:
        for punto in coordenadas:
            lon, lat = float(punto[0]), float(punto[1])
            if not (math.isfinite(lat) and math.isfinite(lon)):
                raise ValueError("coordenada no finita")
            geometria.append([lat, lon])
    except (TypeError, ValueError, IndexError):
        return _resultado_recto(origen, destino, "el trazado recibido no es válido")

    # Asegura que los extremos coincidan con las paradas reales.
    geometria[0] = [lat1, lon1]
    geometria[-1] = [lat2, lon2]
    geometria = simplificar_geometria(geometria)

    resultado = {
        "distancia_m": round(distancia, 1),
        "duracion_s": round(duracion, 1),
        "geometria": geometria,
    }
    servicio.guardar_cache(clave, resultado)
    return {**resultado, "estado": "ok", "aviso": None, "fuente": "osrm"}
