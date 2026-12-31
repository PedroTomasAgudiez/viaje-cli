"""Generación de assets para que una IA (o una persona) maquete el PDF.

Produce un kit autocontenido:
- mapas PNG y/o SVG (generales, por día y por parada), con variantes de capa
  base y opciones de etiquetas/estilo,
- rutas SVG transparentes (solo ruta y marcadores),
- datos.json con el viaje resuelto, totales, paleta y enlaces útiles,
- ruta.geojson con paradas y tramos,
- assets.json como manifiesto.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote

from .errores import ErrorServicio
from .formato import deduplicar, escribir_json_atomico
from .mapas import (
    ATRIBUCION_OSM,
    ETIQUETAS_MAPA,
    ESTILOS_MAPA,
    color_dia,
    generar_mapa,
    generar_ruta_svg,
    paleta_estilo,
)
from .modelo import ETIQUETAS_PERFIL, Parada, Viaje
from .red import ServicioRed

VERSION_ASSETS = 1
AMBITOS = ("viaje", "dias", "paradas")
FORMATOS = ("png", "svg")
EXTRAS = ("rutas", "capas")
ANCHO_POR_DEFECTO = 2000
ALTO_POR_DEFECTO = 1250
ATRIBUCION = {
    "mapas": ATRIBUCION_OSM,
    "rutas": "OSRM / OpenStreetMap",
    "geocodificacion": "Nominatim / OpenStreetMap",
    "licencia_datos": "OpenStreetMap contributors, ODbL 1.0",
}
_PERFILES_DIRECCIONES = {
    "coche": ("fossgis_osrm_car", "driving"),
    "a_pie": ("fossgis_osrm_foot", "walking"),
    "bici": ("fossgis_osrm_bike", "bicycling"),
}


def _ahora_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------------ colores
def bloque_colores(viaje: Viaje, *, estilo: str = "color") -> dict[str, Any]:
    """Paleta usada por los assets, para que la maquetación use los mismos colores."""
    paleta, acento, tinta = paleta_estilo(estilo)
    numeros = [dia.numero for dia in viaje.dias]
    return {
        "acento": acento,
        "tinta": tinta,
        "paleta": list(paleta),
        "por_dia": {str(numero): color_dia(numero, numeros, True, estilo=estilo) for numero in numeros},
    }


# ------------------------------------------------------------------ enlaces
def _enlaces_parada(lat: float, lon: float) -> dict[str, str]:
    punto = f"{lat:.6f},{lon:.6f}"
    return {
        "osm": f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map=17/{lat:.6f}/{lon:.6f}",
        "google_maps": f"https://www.google.com/maps/search/?api=1&query={quote(punto, safe='')}",
    }


def _enlaces_tramo(lat1: float, lon1: float, lat2: float, lon2: float, perfil: str) -> dict[str, str]:
    engine, travelmode = _PERFILES_DIRECCIONES.get(perfil, _PERFILES_DIRECCIONES["coche"])
    origen = f"{lat1:.6f},{lon1:.6f}"
    destino = f"{lat2:.6f},{lon2:.6f}"
    ruta = quote(f"{origen};{destino}", safe="")
    return {
        "osm": f"https://www.openstreetmap.org/directions?engine={engine}&route={ruta}",
        "google_maps": (
            "https://www.google.com/maps/dir/?api=1"
            f"&origin={quote(origen, safe='')}&destination={quote(destino, safe='')}"
            f"&travelmode={travelmode}"
        ),
    }


def _coordenadas_estado(parada_id: str, estado: dict[str, Any]) -> tuple[float, float]:
    datos = estado.get("paradas", {}).get(parada_id)
    if not isinstance(datos, dict) or "lat" not in datos or "lon" not in datos:
        raise ErrorServicio(
            f"El estado del viaje no contiene coordenadas para la parada «{parada_id}». "
            "Vuelve a ejecutar «viaje preparar --forzar»."
        )
    return float(datos["lat"]), float(datos["lon"])


# ------------------------------------------------------------------ datos
def _datos_parada(parada: Parada, estado: dict[str, Any]) -> dict[str, Any]:
    lat, lon = _coordenadas_estado(parada.id, estado)
    datos_estado = estado["paradas"][parada.id]
    return {
        "id": parada.id,
        "indice": parada.indice,
        "nombre": parada.nombre,
        "dia": parada.dia,
        "lat": lat,
        "lon": lon,
        "direccion": parada.direccion or datos_estado.get("direccion"),
        "direccion_geocodificada": datos_estado.get("direccion_geocodificada"),
        "consulta": parada.consulta or datos_estado.get("consulta"),
        "fuente": datos_estado.get("fuente"),
        "llegada": parada.llegada,
        "salida": parada.salida,
        "horario": parada.horario or None,
        "categoria": parada.categoria,
        "coste": parada.coste,
        "web": parada.web,
        "como_llegar": parada.como_llegar,
        "notas": list(parada.notas),
        "enlaces": _enlaces_parada(lat, lon),
    }


def construir_datos(viaje: Viaje, estado: dict[str, Any], *, estilo: str = "color") -> dict[str, Any]:
    """Devuelve el diccionario que se guarda en datos.json."""
    if estilo not in ESTILOS_MAPA:
        raise ValueError(f"Estilo no válido: «{estilo}». Usa «color» o «gris».")
    numeros_dias = [dia.numero for dia in viaje.dias]
    colores = bloque_colores(viaje, estilo=estilo)
    indices = {p.id: p.indice for p in viaje.paradas}
    nombres = {p.id: p.nombre for p in viaje.paradas}
    resumen_estado = estado.get("resumen", {})

    paradas_datos: list[dict[str, Any]] = []
    for parada in viaje.paradas:
        datos = _datos_parada(parada, estado)
        datos["color"] = color_dia(parada.dia, numeros_dias, True, estilo=estilo)
        paradas_datos.append(datos)

    tramos_datos: list[dict[str, Any]] = []
    for tramo in estado.get("tramos", []):
        desde = tramo.get("desde")
        hasta = tramo.get("hasta")
        enlaces: dict[str, str] = {}
        try:
            lat1, lon1 = _coordenadas_estado(str(desde), estado)
            lat2, lon2 = _coordenadas_estado(str(hasta), estado)
            enlaces = _enlaces_tramo(lat1, lon1, lat2, lon2, str(tramo.get("perfil") or viaje.perfil))
        except ErrorServicio:
            enlaces = {}
        tramos_datos.append(
            {
                "dia": tramo.get("dia"),
                "desde": desde,
                "hasta": hasta,
                "desde_indice": indices.get(desde),
                "hasta_indice": indices.get(hasta),
                "desde_nombre": nombres.get(desde),
                "hasta_nombre": nombres.get(hasta),
                "perfil": tramo.get("perfil"),
                "estado": tramo.get("estado"),
                "distancia_m": tramo.get("distancia_m"),
                "duracion_s": tramo.get("duracion_s"),
                "aviso": tramo.get("aviso"),
                "fuente": tramo.get("fuente"),
                "puntos_geometria": len(tramo.get("geometria") or []),
                "enlaces": enlaces,
            }
        )

    dias_datos: list[dict[str, Any]] = []
    for dia in viaje.dias:
        paradas_ids = [p.id for p in viaje.paradas if p.dia == dia.numero]
        tramos_dia = [t for t in tramos_datos if t.get("dia") == dia.numero and t.get("estado") == "ok"]
        alojamiento = None
        if dia.alojamiento is not None:
            alojamiento = {
                "nombre": dia.alojamiento.nombre,
                "direccion": dia.alojamiento.direccion,
                "notas": list(dia.alojamiento.notas),
            }
        dias_datos.append(
            {
                "numero": dia.numero,
                "titulo": dia.titulo,
                "fecha": dia.fecha.isoformat() if dia.fecha else None,
                "color": color_dia(dia.numero, numeros_dias, True, estilo=estilo),
                "paradas": paradas_ids,
                "distancia_m": round(sum(float(t.get("distancia_m") or 0.0) for t in tramos_dia), 1),
                "duracion_s": round(sum(float(t.get("duracion_s") or 0.0) for t in tramos_dia), 1),
                "alojamiento": alojamiento,
                "notas": list(dia.notas),
            }
        )

    gastos: list[dict[str, Any]] = []
    por_categoria: dict[str, float] = {}
    for gasto in viaje.presupuesto:
        total_gasto = gasto.total(viaje.viajeros)
        por_categoria[gasto.categoria] = round(por_categoria.get(gasto.categoria, 0.0) + total_gasto, 2)
        gastos.append(
            {
                "concepto": gasto.concepto,
                "importe": gasto.importe,
                "importe_total": round(total_gasto, 2),
                "categoria": gasto.categoria,
                "nota": gasto.nota,
                "por_persona": gasto.por_persona,
            }
        )
    total_presupuesto = round(viaje.total_presupuesto, 2)
    presupuesto = {
        "gastos": gastos,
        "por_categoria": por_categoria,
        "total": total_presupuesto,
        "por_persona": round(total_presupuesto / viaje.viajeros, 2),
    }

    return {
        "version": VERSION_ASSETS,
        "generado": _ahora_iso(),
        "titulo": viaje.titulo,
        "subtitulo": viaje.subtitulo,
        "descripcion": viaje.descripcion,
        "zona": viaje.zona,
        "estilo": estilo,
        "fechas": (
            {"inicio": viaje.fechas.inicio.isoformat(), "fin": viaje.fechas.fin.isoformat()}
            if viaje.fechas
            else None
        ),
        "perfil": viaje.perfil,
        "perfil_etiqueta": ETIQUETAS_PERFIL[viaje.perfil],
        "viajeros": viaje.viajeros,
        "moneda": viaje.moneda,
        "resumen": {
            "dias": resumen_estado.get("dias", len(viaje.dias)),
            "paradas": resumen_estado.get("paradas", len(viaje.paradas)),
            "tramos": resumen_estado.get("tramos", len(tramos_datos)),
            "tramos_calculados": resumen_estado.get("tramos_calculados", 0),
            "tramos_sin_ruta": resumen_estado.get("tramos_sin_ruta", 0),
            "distancia_total_m": resumen_estado.get("distancia_total_m", 0.0),
            "duracion_total_s": resumen_estado.get("duracion_total_s", 0.0),
            "presupuesto_total": total_presupuesto,
            "presupuesto_por_persona": presupuesto["por_persona"],
        },
        "colores": colores,
        "dias": dias_datos,
        "paradas": paradas_datos,
        "tramos": tramos_datos,
        "presupuesto": presupuesto,
        "notas": list(viaje.notas),
        "checklist": list(viaje.checklist),
        "atribucion": dict(ATRIBUCION),
    }


def construir_geojson(viaje: Viaje, estado: dict[str, Any], *, estilo: str = "color") -> dict[str, Any]:
    """FeatureCollection con paradas (Point) y tramos (LineString) en WGS84 (lon, lat)."""
    numeros_dias = [dia.numero for dia in viaje.dias]
    indices = {p.id: p.indice for p in viaje.paradas}
    nombres = {p.id: p.nombre for p in viaje.paradas}
    features: list[dict[str, Any]] = []

    for parada in viaje.paradas:
        lat, lon = _coordenadas_estado(parada.id, estado)
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {
                    "tipo": "parada",
                    "id": parada.id,
                    "indice": parada.indice,
                    "nombre": parada.nombre,
                    "dia": parada.dia,
                    "categoria": parada.categoria,
                    "llegada": parada.llegada,
                    "salida": parada.salida,
                    "color": color_dia(parada.dia, numeros_dias, True, estilo=estilo),
                    "enlaces": _enlaces_parada(lat, lon),
                },
            }
        )

    for tramo in estado.get("tramos", []):
        geometria = tramo.get("geometria") or []
        coordenadas = [[float(lon), float(lat)] for lat, lon in geometria]
        if not coordenadas:
            continue
        if len(coordenadas) == 1:
            # Un tramo de distancia cero sigue siendo un LineString válido con dos puntos iguales.
            coordenadas = [coordenadas[0], list(coordenadas[0])]
        desde = tramo.get("desde")
        hasta = tramo.get("hasta")
        dia = tramo.get("dia")
        enlaces: dict[str, str] = {}
        try:
            lat1, lon1 = _coordenadas_estado(str(desde), estado)
            lat2, lon2 = _coordenadas_estado(str(hasta), estado)
            enlaces = _enlaces_tramo(lat1, lon1, lat2, lon2, str(tramo.get("perfil") or viaje.perfil))
        except ErrorServicio:
            enlaces = {}
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": coordenadas},
                "properties": {
                    "tipo": "tramo",
                    "dia": dia,
                    "desde": desde,
                    "hasta": hasta,
                    "desde_indice": indices.get(desde),
                    "hasta_indice": indices.get(hasta),
                    "desde_nombre": nombres.get(desde),
                    "hasta_nombre": nombres.get(hasta),
                    "perfil": tramo.get("perfil"),
                    "estado": tramo.get("estado"),
                    "distancia_m": tramo.get("distancia_m"),
                    "duracion_s": tramo.get("duracion_s"),
                    "fuente": tramo.get("fuente"),
                    "color": color_dia(dia, numeros_dias, True, estilo=estilo),
                    "enlaces": enlaces,
                },
            }
        )

    return {
        "type": "FeatureCollection",
        "name": viaje.titulo,
        "estilo": estilo,
        "atribucion": ATRIBUCION_OSM,
        "features": features,
    }


# ------------------------------------------------------------------ manifiesto
def _leer_archivos_manifiesto(ruta_manifiesto: Path) -> tuple[list[str], bool]:
    """Devuelve (rutas relativas de mapas/rutas del manifiesto, se_pudo_leer).

    Los archivos de datos (datos.json, ruta.geojson) no se incluyen: siempre
    forman parte del kit y se sobrescriben, nunca se borran en la limpieza.
    """
    if not ruta_manifiesto.is_file():
        return [], True
    try:
        manifiesto = json.loads(ruta_manifiesto.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], False
    if not isinstance(manifiesto, dict):
        return [], False
    archivos: list[str] = []
    for lista in ("mapas", "rutas"):
        for entrada in manifiesto.get(lista) or []:
            if isinstance(entrada, dict) and isinstance(entrada.get("archivo"), str):
                archivos.append(entrada["archivo"])
    return archivos, True


def _ruta_segura_en(base: Path, relativa: str) -> Path | None:
    """Convierte una ruta relativa del manifiesto en una ruta segura dentro de base.

    Solo se aceptan rutas dentro de ``mapas/`` o ``rutas/``; cualquier otra cosa
    (rutas absolutas, ``..``, nombres sueltos, otras carpetas) se ignora.
    """
    if not isinstance(relativa, str) or not relativa.strip():
        return None
    camino = Path(relativa)
    if camino.is_absolute() or any(parte in ("..", "") for parte in camino.parts) or not camino.parts:
        return None
    if camino.parts[0] not in ("mapas", "rutas") or len(camino.parts) < 2:
        return None
    ruta = base.joinpath(*camino.parts)
    if ruta == base or not ruta.is_relative_to(base):
        return None
    return ruta


def _clave_ruta(relativa: str) -> str:
    """Clave normalizada para comparar rutas relativas (sin distinguir mayúsculas en Windows)."""
    return os.path.normcase(Path(relativa).as_posix())


def _parada_para_mapa(parada: Parada, estado: dict[str, Any]) -> dict[str, Any]:
    lat, lon = _coordenadas_estado(parada.id, estado)
    return {
        "id": parada.id,
        "nombre": parada.nombre,
        "indice": parada.indice,
        "dia": parada.dia,
        "lat": lat,
        "lon": lon,
    }


def _validar_listas(
    ambitos: Iterable[str],
    formatos: Iterable[str],
    extras: Iterable[str],
) -> tuple[list[str], list[str], list[str]]:
    ambitos_lista: list[str] = []
    for ambito in ambitos:
        if ambito not in AMBITOS:
            raise ValueError(f"Ámbito de mapa no válido: «{ambito}». Usa: {', '.join(AMBITOS)}.")
        if ambito not in ambitos_lista:
            ambitos_lista.append(ambito)
    formatos_lista: list[str] = []
    for formato in formatos:
        formato = (formato or "").strip().lower()
        if formato not in FORMATOS:
            raise ValueError(f"Formato de mapa no válido: «{formato}». Usa: {', '.join(FORMATOS)}.")
        if formato not in formatos_lista:
            formatos_lista.append(formato)
    if not formatos_lista:
        raise ValueError("Debes indicar al menos un formato de mapa (png o svg).")
    extras_lista: list[str] = []
    for extra in extras:
        extra = (extra or "").strip().lower()
        if extra not in EXTRAS:
            raise ValueError(f"Extra no válido: «{extra}». Usa: {', '.join(EXTRAS)}.")
        if extra not in extras_lista:
            extras_lista.append(extra)
    return ambitos_lista, formatos_lista, extras_lista


def _entrada_mapa(
    meta: dict[str, Any],
    *,
    archivo: str,
    ambito: str,
    nombre: str,
    capa: str,
    paradas_scope: list[dict[str, Any]],
    tramos_scope: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "archivo": archivo,
        "formato": meta["formato"],
        "ambito": ambito,
        "nombre": nombre,
        "capa": capa,
        "ancho": meta["ancho"],
        "alto": meta["alto"],
        "modo": meta["modo"],
        "zoom": meta["zoom"],
        "proyeccion": meta["proyeccion"],
        "paradas": [p["id"] for p in paradas_scope],
        "tramos": len(tramos_scope) if capa == "completa" else 0,
        "avisos": list(meta.get("avisos") or []),
    }


def generar_activos(
    viaje: Viaje,
    estado: dict[str, Any],
    servicio: ServicioRed,
    salida_dir: Path,
    *,
    ambitos: Iterable[str] = ("viaje", "dias"),
    formatos: Iterable[str] = ("png",),
    extras: Iterable[str] = (),
    etiquetas: str = "numeros",
    estilo: str = "color",
    ancho: int = ANCHO_POR_DEFECTO,
    alto: int = ALTO_POR_DEFECTO,
    limpiar: bool = False,
) -> dict[str, Any]:
    """Genera el kit de assets en ``salida_dir`` y devuelve su manifiesto resumido.

    - ``extras``: ``"rutas"`` genera SVG transparentes solo de ruta;
      ``"capas"`` genera una variante base por cada mapa seleccionado.
    - ``etiquetas``: ``numeros``, ``nombres`` o ``ninguna``.
    - ``estilo``: ``color`` o ``gris`` (afecta a mapas, rutas, colores y datos).
    - ``limpiar``: elimina los archivos listados en el manifiesto anterior que
      ya no formen parte del kit nuevo (solo dentro de ``salida_dir``).
    """
    ambitos_lista, formatos_lista, extras_lista = _validar_listas(ambitos, formatos, extras)
    if etiquetas not in ETIQUETAS_MAPA:
        raise ValueError(f"Etiquetas no válidas: «{etiquetas}». Usa «numeros», «nombres» o «ninguna».")
    if estilo not in ESTILOS_MAPA:
        raise ValueError(f"Estilo no válido: «{estilo}». Usa «color» o «gris».")
    if ancho < 320 or alto < 240:
        raise ValueError("El mapa debe medir al menos 320 × 240 píxeles.")

    salida_dir = Path(salida_dir).expanduser().resolve()
    if salida_dir.exists() and not salida_dir.is_dir():
        raise ValueError(f"«{salida_dir}» existe y no es un directorio.")
    mapas_dir = salida_dir / "mapas"
    rutas_dir = salida_dir / "rutas"
    try:
        salida_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ErrorServicio(f"No se pudo preparar la carpeta de assets «{salida_dir}»: {exc}") from exc

    ruta_datos = salida_dir / "datos.json"
    ruta_geojson = salida_dir / "ruta.geojson"
    ruta_manifiesto = salida_dir / "assets.json"
    archivos_anteriores: list[str] = []
    lectura_anterior_ok = True
    if limpiar:
        archivos_anteriores, lectura_anterior_ok = _leer_archivos_manifiesto(ruta_manifiesto)

    avisos: list[str] = []
    numeros_dias = [dia.numero for dia in viaje.dias]
    colores = bloque_colores(viaje, estilo=estilo)
    datos = construir_datos(viaje, estado, estilo=estilo)
    geojson = construir_geojson(viaje, estado, estilo=estilo)
    try:
        escribir_json_atomico(ruta_datos, datos)
        escribir_json_atomico(ruta_geojson, geojson)
    except OSError as exc:
        raise ErrorServicio(f"No se pudieron escribir los datos del viaje en «{salida_dir}»: {exc}") from exc

    paradas_mapa = {p.id: _parada_para_mapa(p, estado) for p in viaje.paradas}
    tramos_mapa = [dict(t) for t in estado.get("tramos", [])]
    entradas_mapas: list[dict[str, Any]] = []
    entradas_rutas: list[dict[str, Any]] = []
    generar_capas = "capas" in extras_lista

    def generar_uno(
        nombre_base: str,
        ambito: str,
        paradas_scope: list[dict[str, Any]],
        tramos_scope: list[dict[str, Any]],
    ) -> None:
        if not paradas_scope:
            return
        try:
            mapas_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ErrorServicio(f"No se pudo crear la carpeta de mapas «{mapas_dir}»: {exc}") from exc
        for formato in formatos_lista:
            ruta_mapa = mapas_dir / f"{nombre_base}.{formato}"
            meta = generar_mapa(
                ruta_mapa,
                paradas_scope,
                tramos_scope,
                servicio,
                formato=formato,
                ancho=ancho,
                alto=alto,
                por_dia=True,
                dias_color=numeros_dias,
                capa="completa",
                etiquetas=etiquetas,
                estilo=estilo,
            )
            avisos.extend(meta.get("avisos") or [])
            entradas_mapas.append(
                _entrada_mapa(
                    meta,
                    archivo=f"mapas/{ruta_mapa.name}",
                    ambito=ambito,
                    nombre=nombre_base,
                    capa="completa",
                    paradas_scope=paradas_scope,
                    tramos_scope=tramos_scope,
                )
            )
            if generar_capas:
                nombre_base_capa = f"{nombre_base}-base"
                ruta_base = mapas_dir / f"{nombre_base_capa}.{formato}"
                meta_base = generar_mapa(
                    ruta_base,
                    paradas_scope,
                    tramos_scope,
                    servicio,
                    formato=formato,
                    ancho=ancho,
                    alto=alto,
                    por_dia=True,
                    dias_color=numeros_dias,
                    capa="base",
                    etiquetas="ninguna",
                    estilo=estilo,
                )
                avisos.extend(meta_base.get("avisos") or [])
                entradas_mapas.append(
                    _entrada_mapa(
                        meta_base,
                        archivo=f"mapas/{ruta_base.name}",
                        ambito=ambito,
                        nombre=nombre_base_capa,
                        capa="base",
                        paradas_scope=paradas_scope,
                        tramos_scope=tramos_scope,
                    )
                )

    # Mapas de ámbito viaje / días / paradas
    if ambitos_lista:
        if "viaje" in ambitos_lista:
            generar_uno(
                "mapa-viaje",
                "viaje",
                [paradas_mapa[p.id] for p in viaje.paradas],
                tramos_mapa,
            )
        if "dias" in ambitos_lista:
            for dia in viaje.dias:
                paradas_dia = [paradas_mapa[p.id] for p in viaje.paradas if p.dia == dia.numero]
                if not paradas_dia:
                    avisos.append(f"El día {dia.numero} no tiene paradas; no se generó mapa-dia-{dia.numero}.")
                    continue
                tramos_dia = [t for t in tramos_mapa if t.get("dia") == dia.numero]
                generar_uno(f"mapa-dia-{dia.numero}", f"dia:{dia.numero}", paradas_dia, tramos_dia)
        if "paradas" in ambitos_lista:
            for parada in viaje.paradas:
                generar_uno(f"mapa-parada-{parada.id}", f"parada:{parada.id}", [paradas_mapa[parada.id]], [])
    elif generar_capas:
        avisos.append("No se generaron capas base porque no se seleccionó ningún mapa (--mapas ninguno).")

    # Rutas SVG transparentes (solo ruta y marcadores, sin teselas)
    if "rutas" in extras_lista:
        try:
            rutas_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ErrorServicio(f"No se pudo crear la carpeta de rutas «{rutas_dir}»: {exc}") from exc

        def generar_ruta(nombre_base: str, ambito: str, paradas_scope: list[dict[str, Any]], tramos_scope: list[dict[str, Any]]) -> None:
            if not paradas_scope:
                return
            ruta_svg = rutas_dir / f"{nombre_base}.svg"
            meta = generar_ruta_svg(
                ruta_svg,
                paradas_scope,
                tramos_scope,
                ancho=ancho,
                alto=alto,
                por_dia=True,
                dias_color=numeros_dias,
                etiquetas=etiquetas,
                estilo=estilo,
            )
            entradas_rutas.append(
                {
                    "archivo": f"rutas/{ruta_svg.name}",
                    "formato": "svg",
                    "tipo": "ruta",
                    "ambito": ambito,
                    "nombre": nombre_base,
                    "ancho": ancho,
                    "alto": alto,
                    "proyeccion": meta["proyeccion"],
                    "paradas": [p["id"] for p in paradas_scope],
                    "tramos": len(tramos_scope),
                    "avisos": [],
                }
            )

        generar_ruta(
            "ruta-viaje",
            "viaje",
            [paradas_mapa[p.id] for p in viaje.paradas],
            tramos_mapa,
        )
        for dia in viaje.dias:
            paradas_dia = [paradas_mapa[p.id] for p in viaje.paradas if p.dia == dia.numero]
            if not paradas_dia:
                continue
            tramos_dia = [t for t in tramos_mapa if t.get("dia") == dia.numero]
            generar_ruta(f"ruta-dia-{dia.numero}", f"dia:{dia.numero}", paradas_dia, tramos_dia)

    # Archivos que forman el kit actual (mapas y rutas)
    actuales_norm = {_clave_ruta(e["archivo"]) for e in entradas_mapas}
    actuales_norm.update(_clave_ruta(e["archivo"]) for e in entradas_rutas)

    # Limpieza de mapas/rutas obsoletos listados en el manifiesto anterior
    eliminados: list[str] = []
    if limpiar:
        if not lectura_anterior_ok:
            avisos.append(
                "No se pudo leer el manifiesto anterior; no se eliminaron assets obsoletos automáticamente."
            )
        else:
            for relativa in archivos_anteriores:
                if _clave_ruta(relativa) in actuales_norm:
                    continue
                ruta_vieja = _ruta_segura_en(salida_dir, relativa)
                if ruta_vieja is None or not ruta_vieja.is_file():
                    continue
                try:
                    ruta_vieja.unlink()
                    eliminados.append(relativa)
                except OSError as exc:
                    avisos.append(f"No se pudo eliminar el asset obsoleto «{relativa}»: {exc}")
            for carpeta in (mapas_dir, rutas_dir):
                try:
                    if carpeta.is_dir() and not any(carpeta.iterdir()):
                        carpeta.rmdir()
                except OSError:
                    pass

    avisos = deduplicar(avisos)
    manifiesto = {
        "version": VERSION_ASSETS,
        "generado": _ahora_iso(),
        "titulo": viaje.titulo,
        "perfil": viaje.perfil,
        "estilo": estilo,
        "etiquetas": etiquetas,
        "datos": "datos.json",
        "geojson": "ruta.geojson",
        "extras": extras_lista,
        "mapas": entradas_mapas,
        "rutas": entradas_rutas,
        "colores": colores,
        "atribucion": dict(ATRIBUCION),
        "avisos": avisos,
    }
    try:
        escribir_json_atomico(ruta_manifiesto, manifiesto)
    except OSError as exc:
        raise ErrorServicio(f"No se pudo escribir el manifiesto en «{ruta_manifiesto}»: {exc}") from exc

    return {
        "ok": True,
        "salida_dir": str(salida_dir),
        "manifiesto": str(ruta_manifiesto),
        "datos": str(ruta_datos),
        "geojson": str(ruta_geojson),
        "titulo": viaje.titulo,
        "perfil": viaje.perfil,
        "estilo": estilo,
        "etiquetas": etiquetas,
        "extras": extras_lista,
        "mapas": entradas_mapas,
        "rutas": entradas_rutas,
        "colores": colores,
        "atribucion": dict(ATRIBUCION),
        "eliminados": eliminados,
        "avisos": avisos,
    }
