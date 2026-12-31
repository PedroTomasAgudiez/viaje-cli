"""Geocodificación de lugares con Nominatim y caché local."""

from __future__ import annotations

import math
from typing import Any

import httpx

from .errores import ErrorServicio, ErrorSinRed
from .formato import sha256_texto
from .red import TTL_GEOCODIFICACION, ServicioRed


def _clave_cache(consulta: str) -> str:
    normalizada = " ".join(consulta.lower().split())
    return f"geocodificacion/{sha256_texto(normalizada)}.json"


def geocodificar(consulta: str, servicio: ServicioRed) -> dict[str, Any]:
    """Devuelve lat, lon y dirección para una consulta.

    Lanza ``ErrorServicio`` si el lugar no se encuentra o el servicio falla.
    """
    consulta = " ".join(consulta.split())
    if not consulta:
        raise ErrorServicio("La consulta de geocodificación está vacía.")

    clave = _clave_cache(consulta)
    en_cache = servicio.leer_cache(clave, TTL_GEOCODIFICACION)
    if isinstance(en_cache, dict) and "lat" in en_cache and "lon" in en_cache:
        resultado = dict(en_cache)
        resultado["fuente"] = "cache"
        resultado["consulta"] = consulta
        return resultado

    if servicio.ajustes.sin_red:
        raise ErrorServicio(
            f"No se puede localizar «{consulta}» sin conexión y no está en la caché local. "
            "Ejecuta el comando con conexión o indica lat/lon en la parada."
        )

    servicio.reservar_turno_persistente("nominatim", servicio.ajustes.espera_nominatim)
    url = f"{servicio.ajustes.nominatim_url}/search"
    parametros = {
        "q": consulta,
        "format": "jsonv2",
        "limit": 1,
        "addressdetails": 0,
        "accept-language": "es",
    }
    try:
        respuesta = servicio.get(url, params=parametros)
    except httpx.TimeoutException as exc:
        raise ErrorServicio(
            f"Tiempo de espera agotado al buscar «{consulta}» en Nominatim. Inténtalo de nuevo."
        ) from exc
    except ErrorSinRed as exc:
        raise ErrorServicio(
            f"No se puede localizar «{consulta}» sin conexión y no está en la caché local."
        ) from exc
    except httpx.RequestError as exc:
        raise ErrorServicio(
            f"No se pudo conectar con Nominatim para buscar «{consulta}»: {exc}"
        ) from exc

    if respuesta.status_code != 200:
        raise ErrorServicio(
            f"Nominatim respondió HTTP {respuesta.status_code} al buscar «{consulta}». "
            "Puede ser un límite temporal del servicio; espera unos segundos e inténtalo de nuevo."
        )
    try:
        datos = respuesta.json()
    except ValueError as exc:
        raise ErrorServicio(f"Nominatim devolvió una respuesta no válida al buscar «{consulta}».") from exc
    if not isinstance(datos, list) or not datos:
        raise ErrorServicio(
            f"No se encontró el lugar «{consulta}». Prueba con una consulta más precisa "
            "(incluye ciudad y país) o indica lat/lon en la parada."
        )

    primero = datos[0]
    try:
        lat = float(primero["lat"])
        lon = float(primero["lon"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ErrorServicio(f"Nominatim devolvió coordenadas no válidas para «{consulta}».") from exc
    if not (math.isfinite(lat) and math.isfinite(lon)) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ErrorServicio(f"Nominatim devolvió coordenadas fuera de rango para «{consulta}».")

    resultado = {
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "direccion": str(primero.get("display_name") or consulta).strip(),
        "consulta": consulta,
    }
    servicio.guardar_cache(clave, resultado)
    return {**resultado, "fuente": "nominatim"}
