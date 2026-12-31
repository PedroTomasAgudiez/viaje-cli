"""Preparación del viaje: geocodificación, rutas y estado derivado."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .errores import ErrorServicio
from .formato import deduplicar, escribir_json_atomico, sha256_archivo
from .lugares import geocodificar
from .modelo import Viaje, cargar_viaje
from .red import ServicioRed
from .rutas import calcular_tramo

VERSION_ESTADO = 1


def ruta_estado(ruta_yaml: Path) -> Path:
    """Devuelve la ruta del estado derivado que acompaña al YAML."""
    return ruta_yaml.resolve().parent / ".viaje" / "estado.json"


def _ahora_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def preparar_viaje(
    viaje: Viaje,
    avisos_validacion: list[str],
    servicio: ServicioRed,
    *,
    huella: str = "",
) -> dict[str, Any]:
    """Geocodifica las paradas pendientes y calcula todos los tramos del viaje."""
    avisos = list(avisos_validacion)
    paradas_estado: dict[str, dict[str, Any]] = {}
    errores: list[dict[str, str | None]] = []

    for parada in viaje.paradas:
        if parada.tiene_coordenadas:
            paradas_estado[parada.id] = {
                "id": parada.id,
                "nombre": parada.nombre,
                "lat": round(float(parada.lat), 6),
                "lon": round(float(parada.lon), 6),
                "direccion": parada.direccion,
                "direccion_geocodificada": None,
                "consulta": parada.consulta,
                "fuente": "yaml",
            }
            continue

        consulta = viaje.consulta_para(parada) or parada.nombre
        try:
            resultado = geocodificar(consulta, servicio)
        except ErrorServicio as exc:
            errores.append({"campo": f"paradas[id={parada.id}]", "mensaje": str(exc)})
            continue
        except Exception as exc:  # pragma: no cover - salvaguarda ante fallos inesperados
            errores.append(
                {
                    "campo": f"paradas[id={parada.id}]",
                    "mensaje": f"No se pudo localizar «{parada.nombre}»: {exc}",
                }
            )
            continue

        paradas_estado[parada.id] = {
            "id": parada.id,
            "nombre": parada.nombre,
            "lat": resultado["lat"],
            "lon": resultado["lon"],
            "direccion": parada.direccion or resultado.get("direccion"),
            "direccion_geocodificada": resultado.get("direccion"),
            "consulta": resultado.get("consulta", consulta),
            "fuente": resultado.get("fuente", "nominatim"),
        }

    if errores:
        raise ErrorServicio(
            "No se pudieron localizar todas las paradas.",
            errores=errores,
            avisos=deduplicar(avisos),
        )

    tramos: list[dict[str, Any]] = []
    for dia in viaje.dias:
        paradas_dia = viaje.paradas_de_dia(dia.numero)
        for origen, destino in zip(paradas_dia, paradas_dia[1:]):
            datos_origen = paradas_estado[origen.id]
            datos_destino = paradas_estado[destino.id]
            resultado = calcular_tramo(
                (datos_origen["lat"], datos_origen["lon"]),
                (datos_destino["lat"], datos_destino["lon"]),
                viaje.perfil,
                servicio,
            )
            tramo = {
                "dia": dia.numero,
                "desde": origen.id,
                "hasta": destino.id,
                "perfil": viaje.perfil,
                "estado": resultado["estado"],
                "distancia_m": resultado["distancia_m"],
                "duracion_s": resultado["duracion_s"],
                "geometria": resultado["geometria"],
                "aviso": resultado["aviso"],
                "fuente": resultado["fuente"],
            }
            tramos.append(tramo)
            if resultado.get("aviso"):
                avisos.append(
                    f"Día {dia.numero}, tramo «{origen.nombre}» → «{destino.nombre}»: {resultado['aviso']}"
                )

    calculados = [t for t in tramos if t["estado"] == "ok"]
    resumen = {
        "dias": len(viaje.dias),
        "paradas": len(viaje.paradas),
        "tramos": len(tramos),
        "tramos_calculados": len(calculados),
        "tramos_sin_ruta": len(tramos) - len(calculados),
        "distancia_total_m": round(sum(float(t["distancia_m"] or 0.0) for t in calculados), 1),
        "duracion_total_s": round(sum(float(t["duracion_s"] or 0.0) for t in calculados), 1),
    }

    return {
        "version": VERSION_ESTADO,
        "generado": _ahora_iso(),
        "huella": huella,
        "perfil": viaje.perfil,
        "paradas": paradas_estado,
        "tramos": tramos,
        "resumen": resumen,
        "avisos": deduplicar(avisos),
    }


def leer_estado(ruta_yaml: Path) -> dict[str, Any] | None:
    ruta = ruta_estado(ruta_yaml)
    if not ruta.is_file():
        return None
    try:
        with ruta.open("r", encoding="utf-8") as archivo:
            estado = json.load(archivo)
        if not isinstance(estado, dict) or estado.get("version") != VERSION_ESTADO:
            return None
        return estado
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def estado_actualizado(estado: dict[str, Any] | None, huella: str, viaje: Viaje) -> bool:
    if not (
        isinstance(estado, dict)
        and estado.get("huella") == huella
        and estado.get("perfil") == viaje.perfil
        and isinstance(estado.get("paradas"), dict)
        and isinstance(estado.get("tramos"), list)
        and isinstance(estado.get("resumen"), dict)
    ):
        return False
    paradas = estado["paradas"]
    return all(
        isinstance(paradas.get(p.id), dict)
        and "lat" in paradas[p.id]
        and "lon" in paradas[p.id]
        for p in viaje.paradas
    )


def preparar_archivo(
    ruta_yaml: Path,
    servicio: ServicioRed,
    *,
    forzar: bool = False,
) -> tuple[dict[str, Any], bool, Viaje, list[str]]:
    """Carga el YAML y devuelve (estado, reutilizado, viaje, avisos).

    Reutiliza ``.viaje/estado.json`` si el YAML no ha cambiado y no se fuerza.
    """
    ruta_yaml = ruta_yaml.expanduser().resolve()
    viaje, avisos_validacion = cargar_viaje(ruta_yaml)
    huella = sha256_archivo(ruta_yaml)

    if not forzar:
        estado = leer_estado(ruta_yaml)
        if estado_actualizado(estado, huella, viaje):
            assert estado is not None
            avisos = list(estado.get("avisos") or avisos_validacion)
            return estado, True, viaje, avisos

    estado = preparar_viaje(viaje, avisos_validacion, servicio, huella=huella)
    try:
        escribir_json_atomico(ruta_estado(ruta_yaml), estado)
    except OSError as exc:
        raise ErrorServicio(f"No se pudo guardar el estado del viaje en «{ruta_estado(ruta_yaml)}»: {exc}") from exc
    return estado, False, viaje, list(estado.get("avisos") or [])


def vista_publica_estado(estado: dict[str, Any]) -> dict[str, Any]:
    """Versión del estado sin geometrías, pensada para salida JSON de la CLI."""
    paradas = []
    for datos in estado.get("paradas", {}).values():
        paradas.append(dict(datos))
    tramos = []
    for tramo in estado.get("tramos", []):
        copia = {k: v for k, v in tramo.items() if k != "geometria"}
        copia["puntos_geometria"] = len(tramo.get("geometria") or [])
        tramos.append(copia)
    return {
        "version": estado.get("version"),
        "generado": estado.get("generado"),
        "perfil": estado.get("perfil"),
        "resumen": estado.get("resumen", {}),
        "paradas": paradas,
        "tramos": tramos,
        "avisos": list(estado.get("avisos") or []),
    }
