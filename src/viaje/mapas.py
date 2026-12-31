"""Mapas y rutas estáticas (PNG y SVG) con teselas de OpenStreetMap.

Los mapas son assets independientes: no incluyen títulos, marcos ni maquetación
de PDF. La persona o IA que compone el documento decide cómo integrarlos.

Variantes:
- ``capa="completa"``: teselas + ruta + paradas + escala/norte/atribución.
- ``capa="base"``: teselas (o fondo esquemático) + escala/norte/atribución, sin
  ruta ni marcadores, pensada para superponer etiquetas usando ``proyeccion``.
- ``generar_ruta_svg``: SVG transparente con solo la ruta y los marcadores.
- ``etiquetas``: ``numeros`` (por defecto), ``nombres`` (número + etiqueta con
  el nombre) o ``ninguna`` (marcadores sin texto).
- ``estilo``: ``color`` (por defecto) o ``gris`` (mapa en escala de grises con
  paleta de rutas en tonos tinta).
"""

from __future__ import annotations

import base64
import functools
import html
import math
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .errores import ErrorSinRed
from .formato import deduplicar, escribir_bytes_atomico, formato_distancia, limitar_texto
from .red import ServicioRed

FORMATOS_MAPA = ("png", "svg")
CAPAS_MAPA = ("completa", "base")
ETIQUETAS_MAPA = ("numeros", "nombres", "ninguna")
ESTILOS_MAPA = ("color", "gris")

PALETA_DIAS = (
    "#D9480F",
    "#1971C2",
    "#2B8A3E",
    "#9C36B5",
    "#C2255C",
    "#0C8599",
    "#5F3DC4",
    "#A61E4D",
)
# Paleta de grises neutros (R = G = B) para que el estilo «gris» sea monocromo real.
PALETA_GRIS = (
    "#222222",
    "#666666",
    "#3A3A3A",
    "#7A7A7A",
    "#111111",
    "#555555",
    "#4A4A4A",
    "#707070",
)
COLOR_ACENTO = PALETA_DIAS[0]
COLOR_ACENTO_GRIS = PALETA_GRIS[0]
COLOR_TINTA = "#14213D"
COLOR_TINTA_GRIS = "#111111"
ATRIBUCION_OSM = "© OpenStreetMap contributors"

_NAVY_RGB = (20, 33, 61)
_TINTA_GRIS_RGB = (17, 17, 17)
_TINTA_RGB = (38, 43, 56)
_BORDE_RGB = (217, 210, 197)
_BORDE_GRIS_RGB = (212, 212, 212)
_MAX_LAT_MERCATOR = 85.05112878
_ZOOM_MAX = 16
_ZOOM_MIN_NORMAL = 3
_ZOOM_MIN_MUNDIAL = 2
_MAX_TESELAS = 96
_FUENTE_SVG = "Segoe UI, Arial, Helvetica, sans-serif"


# --------------------------------------------------------------------- colores
def _hex_rgb(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    return tuple(int(color[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def paleta_estilo(estilo: str) -> tuple[tuple[str, ...], str, str]:
    """Devuelve (paleta, color de acento, color de tinta) para un estilo."""
    if estilo == "gris":
        return PALETA_GRIS, COLOR_ACENTO_GRIS, COLOR_TINTA_GRIS
    return PALETA_DIAS, COLOR_ACENTO, COLOR_TINTA


def dias_ordenados(paradas: list[dict[str, Any]], tramos: list[dict[str, Any]]) -> list[int]:
    """Días presentes en paradas/tramos, en orden ascendente."""
    dias: set[int] = set()
    for parada in paradas:
        if parada.get("dia") is not None:
            dias.add(int(parada["dia"]))
    for tramo in tramos:
        if tramo.get("dia") is not None:
            dias.add(int(tramo["dia"]))
    return sorted(dias)


def color_dia(
    dia: int | None,
    dias: list[int],
    por_dia: bool = True,
    *,
    estilo: str = "color",
) -> str:
    """Color hex asociado a un día dentro de un conjunto ordenado de días."""
    paleta, acento, _tinta = paleta_estilo(estilo)
    if not por_dia or len(dias) <= 1 or dia is None or dia not in dias:
        return acento
    return paleta[dias.index(dia) % len(paleta)]


# ------------------------------------------------------------------ proyección
@dataclass
class _Encuadre:
    ancho: int
    alto: int
    zoom: int
    escala: float
    ox: float
    oy: float
    u: float
    lat_min: float
    lat_max: float
    lon_min: float
    lon_max: float

    def pixel(self, lat: float, lon: float) -> tuple[float, float]:
        x, y = _mundo(lon, _clamp_lat(lat), self.zoom, self.escala)
        return x - self.ox, y - self.oy


def _clamp_lat(lat: float) -> float:
    return max(-_MAX_LAT_MERCATOR, min(_MAX_LAT_MERCATOR, lat))


def _mundo(lon: float, lat: float, zoom: int, escala: float = 1.0) -> tuple[float, float]:
    """Proyección Web Mercator a píxeles del mundo para un zoom y escala."""
    tamano = 256.0 * (2 ** zoom) * escala
    x = (lon + 180.0) / 360.0 * tamano
    seno = math.sin(math.radians(_clamp_lat(lat)))
    y = (0.5 - math.log((1.0 + seno) / (1.0 - seno)) / (4.0 * math.pi)) * tamano
    return x, y


def _validar_paradas_y_tramos(
    paradas: list[dict[str, Any]],
    tramos: list[dict[str, Any]],
) -> list[tuple[float, float]]:
    if not paradas:
        raise ValueError("No hay paradas para dibujar el mapa.")
    coordenadas: list[tuple[float, float]] = []
    for parada in paradas:
        try:
            lat, lon = float(parada["lat"]), float(parada["lon"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Hay una parada sin coordenadas válidas.") from exc
        if not (math.isfinite(lat) and math.isfinite(lon)) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Hay una parada con coordenadas no válidas.")
        coordenadas.append((_clamp_lat(lat), lon))
    for tramo in tramos:
        for punto in tramo.get("geometria") or []:
            try:
                lat, lon = float(punto[0]), float(punto[1])
            except (TypeError, ValueError, IndexError) as exc:
                raise ValueError("Hay un tramo con geometría no válida.") from exc
            if not (math.isfinite(lat) and math.isfinite(lon)):
                raise ValueError("Hay un tramo con geometría no válida.")
            coordenadas.append((_clamp_lat(lat), lon))
    return coordenadas


def _calcular_encuadre(coordenadas: list[tuple[float, float]], ancho: int, alto: int) -> _Encuadre:
    lats = [c[0] for c in coordenadas]
    lons = [c[1] for c in coordenadas]
    lat_min, lat_max = min(lats), max(lats)
    lon_min, lon_max = min(lons), max(lons)
    lat_media = (lat_min + lat_max) / 2.0
    cos_lat = max(0.15, math.cos(math.radians(lat_media)))

    # Si todos los puntos están muy juntos, ampliamos el encuadre para dar contexto.
    if (lat_max - lat_min) < 0.004 and (lon_max - lon_min) * cos_lat < 0.004:
        delta_lat = 0.0032
        delta_lon = 0.0048 / cos_lat
        lat_min, lat_max = lat_media - delta_lat, lat_media + delta_lat
        lon_media = (lon_min + lon_max) / 2.0
        lon_min, lon_max = lon_media - delta_lon, lon_media + delta_lon

    u = max(0.55, min(1.25, min(ancho / 1800.0, alto / 1100.0) * 1.15))
    pad_x = max(46, int(round(ancho * 0.055)))
    pad_y = max(40, int(round(alto * 0.065)))

    zoom_elegido: int | None = None
    escala = 1.0
    for zoom in range(_ZOOM_MAX, _ZOOM_MIN_NORMAL - 1, -1):
        puntos_mundo = [_mundo(lon, lat, zoom) for lat, lon in coordenadas]
        xs = [p[0] for p in puntos_mundo]
        ys = [p[1] for p in puntos_mundo]
        if (max(xs) - min(xs)) + 2 * pad_x <= ancho and (max(ys) - min(ys)) + 2 * pad_y <= alto:
            zoom_elegido = zoom
            break
    if zoom_elegido is None:
        zoom_elegido = _ZOOM_MIN_MUNDIAL
        puntos_mundo = [_mundo(lon, lat, zoom_elegido) for lon, lat in coordenadas]
        xs = [p[0] for p in puntos_mundo]
        ys = [p[1] for p in puntos_mundo]
        ancho_ruta = max(1.0, max(xs) - min(xs))
        alto_ruta = max(1.0, max(ys) - min(ys))
        mundo_zoom = 256.0 * (2 ** zoom_elegido)
        escala = min(
            (ancho - 2 * pad_x) / ancho_ruta,
            (alto - 2 * pad_y) / alto_ruta,
            ancho / mundo_zoom,
            alto / mundo_zoom,
        )
        escala = max(0.12, escala)
    zoom = zoom_elegido

    puntos_mundo = [_mundo(lon, lat, zoom, escala) for lat, lon in coordenadas]
    xs = [p[0] for p in puntos_mundo]
    ys = [p[1] for p in puntos_mundo]
    centro_x = (min(xs) + max(xs)) / 2.0
    centro_y = (min(ys) + max(ys)) / 2.0
    mundo_px = 256.0 * (2 ** zoom) * escala

    ox = centro_x - ancho / 2.0
    oy = centro_y - alto / 2.0
    if mundo_px >= ancho:
        ox = min(max(ox, 0.0), mundo_px - ancho)
    else:
        ox = (mundo_px - ancho) / 2.0
    if mundo_px >= alto:
        oy = min(max(oy, 0.0), mundo_px - alto)
    else:
        oy = (mundo_px - alto) / 2.0

    return _Encuadre(
        ancho=ancho,
        alto=alto,
        zoom=zoom,
        escala=escala,
        ox=ox,
        oy=oy,
        u=u,
        lat_min=lat_min,
        lat_max=lat_max,
        lon_min=lon_min,
        lon_max=lon_max,
    )


def _proyeccion_publica(encuadre: _Encuadre, paradas: list[dict[str, Any]]) -> dict[str, Any]:
    """Posiciones en píxeles de cada parada sobre el mapa, para superponer capas."""
    posiciones: list[dict[str, Any]] = []
    for parada in paradas:
        x, y = encuadre.pixel(float(parada["lat"]), float(parada["lon"]))
        identificador = parada.get("id")
        if identificador is None:
            identificador = str(parada.get("indice", ""))
        posiciones.append(
            {
                "id": identificador,
                "indice": parada.get("indice"),
                "x": round(x, 2),
                "y": round(y, 2),
            }
        )
    return {
        "zoom": encuadre.zoom,
        "escala": round(encuadre.escala, 4),
        "paradas": posiciones,
    }


# --------------------------------------------------------------------- fuentes
def _candidatos_fuente(negrita: bool) -> list[str]:
    variable = os.environ.get("VIAJE_FUENTE_NEGRITA" if negrita else "VIAJE_FUENTE")
    candidatos: list[str] = []
    if variable:
        candidatos.append(variable)
    if os.name == "nt":
        carpeta = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        nombres = ("segoeuib.ttf", "arialbd.ttf") if negrita else ("segoeui.ttf", "arial.ttf")
        candidatos.extend(str(carpeta / nombre) for nombre in nombres)
    elif os.name == "darwin":
        if negrita:
            candidatos.extend(
                [
                    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                    "/System/Library/Fonts/Helvetica.ttc",
                ]
            )
        else:
            candidatos.extend(
                [
                    "/System/Library/Fonts/Supplemental/Arial.ttf",
                    "/System/Library/Fonts/Helvetica.ttc",
                ]
            )
    else:
        if negrita:
            candidatos.extend(
                [
                    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
                    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
                ]
            )
        else:
            candidatos.extend(
                [
                    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
                    "/usr/share/fonts/TTF/DejaVuSans.ttf",
                ]
            )
    return candidatos


@functools.lru_cache(maxsize=64)
def _fuente(negrita: bool, tamano: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    tamano = max(8, int(tamano))
    for candidato in _candidatos_fuente(negrita):
        try:
            if Path(candidato).is_file():
                return ImageFont.truetype(candidato, size=tamano)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=tamano)
    except TypeError:  # Pillow antiguo sin tamaño en load_default
        return ImageFont.load_default()


# --------------------------------------------------------------------- teselas
@dataclass
class _Teselas:
    modo: str
    crudas: list[tuple[int, int]]
    resultados: dict[tuple[int, int], tuple[str, bytes | None]]
    teselas: int
    cache: int
    descargadas: int


def _descargar_tesela(
    servicio: ServicioRed, zoom: int, x: int, y: int
) -> tuple[str, bytes | None]:
    """Devuelve (estado, bytes) con estado «cache», «descargada», «sin_red» o «error»."""
    datos = servicio.leer_tesela(zoom, x, y)
    if datos is not None:
        return "cache", datos
    if servicio.ajustes.sin_red:
        return "sin_red", None
    url = servicio.ajustes.tile_url.format(z=zoom, x=x, y=y)
    ultimo_estado = "error"
    espera_base = max(0.0, float(servicio.ajustes.espera_reintento_tesela))
    for intento in range(3):
        if intento > 0 and espera_base > 0:
            # Un pequeño respiro antes de reintentar evita fallos transitorios de carga.
            time.sleep(espera_base * (1.0 if intento == 1 else 2.2))
        servicio.esperar_turno_memoria("teselas_red", max(0.0, float(servicio.ajustes.espera_teselas)))
        try:
            respuesta = servicio.get(url)
        except ErrorSinRed:
            return "sin_red", None
        except Exception:
            ultimo_estado = "error"
            continue
        if respuesta.status_code != 200:
            ultimo_estado = "error"
            continue
        contenido = respuesta.content
        tipo = respuesta.headers.get("content-type", "")
        if not contenido or (tipo and not tipo.lower().startswith("image/")):
            ultimo_estado = "error"
            continue
        try:
            with Image.open(BytesIO(contenido)) as prueba:
                prueba.verify()
        except Exception:
            ultimo_estado = "error"
            continue
        try:
            servicio.guardar_tesela(zoom, x, y, contenido)
        except OSError:
            pass
        return "descargada", contenido
    return ultimo_estado, None


def _recolectar_teselas(servicio: ServicioRed, encuadre: _Encuadre, avisos: list[str]) -> _Teselas:
    """Descarga o lee de caché las teselas necesarias para el encuadre."""
    zoom, escala, ox, oy, ancho, alto = (
        encuadre.zoom,
        encuadre.escala,
        encuadre.ox,
        encuadre.oy,
        encuadre.ancho,
        encuadre.alto,
    )
    n = 2 ** zoom
    tam = 256.0 * escala
    tx0 = math.floor(ox / tam)
    tx1 = math.floor((ox + ancho - 1) / tam)
    ty0 = max(0, math.floor(oy / tam))
    ty1 = min(n - 1, math.floor((oy + alto - 1) / tam))
    crudas = [(tx, ty) for tx in range(tx0, tx1 + 1) for ty in range(ty0, ty1 + 1)]
    if not crudas or len(crudas) > _MAX_TESELAS:
        avisos.append(
            "El área del mapa requiere demasiadas teselas para un solo plano; se usó el mapa esquemático."
        )
        return _Teselas("esquematico", [], {}, 0, 0, 0)

    unicas = sorted({(tx % n, ty) for tx, ty in crudas})
    resultados: dict[tuple[int, int], tuple[str, bytes | None]] = {}
    with ThreadPoolExecutor(max_workers=min(2, len(unicas))) as ejecutor:
        futuros = {
            (mod, ty): ejecutor.submit(_descargar_tesela, servicio, zoom, mod, ty)
            for mod, ty in unicas
        }
        for clave, futuro in futuros.items():
            try:
                resultados[clave] = futuro.result()
            except Exception:
                resultados[clave] = ("error", None)

    # Comprobamos que todas las teselas (también las de caché) son imágenes válidas.
    for clave, (estado, contenido) in list(resultados.items()):
        if estado in ("error", "sin_red") or contenido is None:
            continue
        try:
            with Image.open(BytesIO(contenido)) as prueba:
                prueba.verify()
        except Exception:
            resultados[clave] = ("error", None)

    estados = [estado for estado, _ in resultados.values()]
    fallidas = sum(1 for estado in estados if estado in ("error", "sin_red"))
    meta = _Teselas(
        modo="teselas",
        crudas=crudas,
        resultados=resultados,
        teselas=len(unicas),
        cache=sum(1 for estado in estados if estado == "cache"),
        descargadas=sum(1 for estado in estados if estado == "descargada"),
    )
    if fallidas:
        fallos_sin_red = [estado for estado in estados if estado == "sin_red"]
        if fallos_sin_red and len(fallos_sin_red) == fallidas:
            avisos.append(
                "No hay teselas en caché suficientes y el modo sin conexión está activo; "
                "se usó el mapa esquemático."
            )
        else:
            avisos.append(
                f"No se pudieron obtener {fallidas} de {len(unicas)} teselas del mapa; "
                "se usó el mapa esquemático."
            )
        meta.modo = "esquematico"
        meta.resultados = {}
        meta.crudas = []
    return meta


# --------------------------------------------------------------- estilos y ruta
def _elegir_distancia_barra(objetivo_m: float) -> float:
    if objetivo_m <= 0 or not math.isfinite(objetivo_m):
        return 100.0
    exponente = math.floor(math.log10(objetivo_m))
    base = objetivo_m / (10 ** exponente)
    elegida = 1.0
    for opcion in (1.0, 2.0, 5.0):
        if opcion <= base + 1e-9:
            elegida = opcion
    return elegida * (10 ** exponente)


def _datos_escala(encuadre: _Encuadre) -> dict[str, Any]:
    u = encuadre.u
    k = max(0.55, min(1.25, u))
    margen = int(round(26 * u))
    lat_escala = (encuadre.lat_min + encuadre.lat_max) / 2.0
    metros_por_pixel = (
        40075016.686 * max(0.05, math.cos(math.radians(lat_escala))) / (256.0 * (2 ** encuadre.zoom) * encuadre.escala)
    )
    objetivo_px = 150.0 * k
    distancia_m = _elegir_distancia_barra(objetivo_px * metros_por_pixel)
    barra_px = max(18.0, distancia_m / metros_por_pixel)
    barra_px = min(barra_px, encuadre.ancho * 0.32)
    etiqueta = formato_distancia(distancia_m)
    alto_caja = max(46, int(round(62 * u)))
    return {
        "u": u,
        "k": k,
        "margen": margen,
        "distancia_m": distancia_m,
        "barra_px": barra_px,
        "etiqueta": etiqueta,
        "alto_caja": alto_caja,
        "fuente_tamano": max(12, int(round(17 * u))),
        "grosor": max(2, int(round(4 * u))),
        "y_caja": encuadre.alto - margen - alto_caja,
    }


def _trazados_px(
    tramos: list[dict[str, Any]],
    encuadre: _Encuadre,
    colores_hex: dict[int, str],
    *,
    acento: str = COLOR_ACENTO,
) -> list[dict[str, Any]]:
    trazados: list[dict[str, Any]] = []
    for tramo in tramos:
        geometria = tramo.get("geometria") or []
        puntos = [encuadre.pixel(float(lat), float(lon)) for lat, lon in geometria]
        if len(puntos) < 2:
            continue
        color_hex = colores_hex.get(tramo.get("dia"), acento)
        trazados.append(
            {
                "puntos": puntos,
                "color": color_hex,
                "color_rgb": _hex_rgb(color_hex),
                "continuo": tramo.get("estado") == "ok",
            }
        )
    return trazados


def _colocar_marcadores(
    paradas: list[dict[str, Any]],
    encuadre: _Encuadre,
    colores_hex: dict[int, str],
    *,
    estilo: str = "color",
) -> list[dict[str, Any]]:
    _paleta, acento, _tinta = paleta_estilo(estilo)
    radio = max(13, int(round(23 * encuadre.u)))
    colocados: list[tuple[float, float]] = []
    marcadores: list[dict[str, Any]] = []
    distancia_min = radio * 1.85
    for parada in paradas:
        x, y = encuadre.pixel(float(parada["lat"]), float(parada["lon"]))
        cx, cy = x, y
        if any(math.hypot(cx - px, cy - py) < distancia_min for px, py in colocados):
            for intento in range(1, 13):
                angulo = -math.pi / 2 + intento * (2 * math.pi / 12)
                cx = x + math.cos(angulo) * radio * 1.75
                cy = y + math.sin(angulo) * radio * 1.75
                if not any(math.hypot(cx - px, cy - py) < distancia_min for px, py in colocados):
                    break
        colocados.append((cx, cy))
        color_hex = colores_hex.get(parada.get("dia"), acento)
        marcadores.append(
            {
                "ancla": (x, y),
                "centro": (cx, cy),
                "color": color_hex,
                "color_rgb": _hex_rgb(color_hex),
                "texto": str(parada.get("indice", "?")),
                "nombre": str(parada.get("nombre") or parada.get("id") or ""),
                "radio": radio,
            }
        )
    return marcadores


def _fuente_atribucion(modo: str) -> str:
    return ATRIBUCION_OSM if modo == "teselas" else "Esquemático · " + ATRIBUCION_OSM


def _colores_colores(estilo: str) -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]:
    """(fondo esquemático, rejilla esquemática, borde de cajas) según estilo."""
    if estilo == "gris":
        return (244, 244, 245), (226, 226, 230), _BORDE_GRIS_RGB
    return (247, 243, 235), (232, 224, 210), _BORDE_RGB


# --------------------------------------------------------------------- PNG
def _fondo_esquematico(ancho: int, alto: int, u: float, estilo: str) -> Image.Image:
    fondo, rejilla, _borde = _colores_colores(estilo)
    lienzo = Image.new("RGB", (ancho, alto), fondo)
    dibujo = ImageDraw.Draw(lienzo)
    paso = max(48, int(round(92 * u)))
    for x in range(-alto, ancho + alto, paso):
        dibujo.line([(x, 0), (x + alto, alto)], fill=rejilla, width=1)
    for x in range(0, ancho + alto, paso):
        dibujo.line([(x, 0), (x - alto, alto)], fill=rejilla, width=1)
    return lienzo


def _linea_discontinua(
    dibujo: ImageDraw.ImageDraw,
    puntos: list[tuple[float, float]],
    color: tuple[int, ...],
    ancho: int,
    largo_trazo: float,
    hueco: float,
) -> None:
    if len(puntos) < 2:
        return
    largo_trazo = max(1.0, float(largo_trazo))
    hueco = max(0.5, float(hueco))
    patron = largo_trazo + hueco
    fase = 0.0
    for (x1, y1), (x2, y2) in zip(puntos, puntos[1:]):
        dx, dy = x2 - x1, y2 - y1
        longitud = math.hypot(dx, dy)
        if longitud <= 1e-9:
            continue
        ux, uy = dx / longitud, dy / longitud
        recorrido = 0.0
        posicion = fase
        if posicion >= largo_trazo:
            # El tramo empieza dentro de un hueco: lo saltamos.
            recorrido = patron - posicion
            posicion = 0.0
        while recorrido < longitud - 1e-9:
            avance = min(largo_trazo - posicion, longitud - recorrido)
            if avance <= 1e-9:
                break
            inicio = recorrido
            fin = recorrido + avance
            dibujo.line(
                [
                    (x1 + ux * inicio, y1 + uy * inicio),
                    (x1 + ux * fin, y1 + uy * fin),
                ],
                fill=color,
                width=ancho,
            )
            recorrido = fin
            posicion += avance
            if recorrido >= longitud - 1e-9:
                break
            # Cada trazo va seguido de un hueco completo antes del siguiente.
            recorrido += hueco
            posicion = 0.0
        fase = (fase + longitud) % patron


def _dibujar_polilinea(
    dibujo: ImageDraw.ImageDraw,
    puntos: list[tuple[float, float]],
    color: tuple[int, ...],
    ancho: int,
) -> None:
    if len(puntos) < 2:
        return
    dibujo.line(puntos, fill=color, width=ancho, joint="curve")
    radio = ancho / 2.0
    for x, y in (puntos[0], puntos[-1]):
        dibujo.ellipse([x - radio, y - radio, x + radio, y + radio], fill=color)


def _caja_etiqueta_png(
    dibujo: ImageDraw.ImageDraw,
    marcador: dict[str, Any],
    encuadre: _Encuadre,
    fuente: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    relleno_x: float,
    relleno_y: float,
    margen_seguridad: float,
) -> tuple[float, float, float, float, str, tuple[int, int, int, int]]:
    """Calcula la caja de la etiqueta de nombre junto a un marcador."""
    u = encuadre.u
    radio = marcador["radio"]
    cx, cy = marcador["centro"]
    nombre = limitar_texto(marcador.get("nombre") or "", 26) or marcador["texto"]
    caja = dibujo.textbbox((0, 0), nombre, font=fuente)
    ancho_texto = caja[2] - caja[0]
    alto_texto = caja[3] - caja[1]
    ancho_caja = ancho_texto + 2 * relleno_x
    alto_caja = alto_texto + 2 * relleno_y
    x = cx + radio + 8 * u
    if x + ancho_caja > encuadre.ancho - margen_seguridad:
        x = cx - radio - 8 * u - ancho_caja
    x = max(margen_seguridad, min(x, encuadre.ancho - margen_seguridad - ancho_caja))
    y = max(margen_seguridad, min(cy - alto_caja / 2.0, encuadre.alto - margen_seguridad - alto_caja))
    return x, y, ancho_caja, alto_caja, nombre, (caja[0], caja[1], caja[2], caja[3])


def _pintar_png(
    encuadre: _Encuadre,
    teselas: _Teselas,
    trazados: list[dict[str, Any]],
    marcadores: list[dict[str, Any]],
    *,
    capa: str,
    etiquetas: str,
    estilo: str,
) -> Image.Image:
    ancho, alto, u = encuadre.ancho, encuadre.alto, encuadre.u
    k = max(0.55, min(1.25, u))
    tinta_rgb = _TINTA_GRIS_RGB if estilo == "gris" else _NAVY_RGB
    _fondo, _rejilla, borde_rgb = _colores_colores(estilo)

    if teselas.modo == "teselas":
        lienzo = Image.new("RGB", (ancho, alto), (233, 237, 240) if estilo == "color" else (236, 236, 236))
        n = 2 ** encuadre.zoom
        tam = 256.0 * encuadre.escala
        lado = max(1, int(round(tam)))
        for tx, ty in teselas.crudas:
            _estado, contenido = teselas.resultados[(tx % n, ty)]
            if contenido is None:
                continue
            with Image.open(BytesIO(contenido)) as original:
                tesela = original.convert("RGB")
                if estilo == "gris":
                    tesela = ImageOps.grayscale(tesela).convert("RGB")
            if tesela.size != (256, 256):
                tesela = tesela.resize((256, 256), Image.Resampling.LANCZOS)
            if lado != 256:
                tesela = tesela.resize((lado, lado), Image.Resampling.LANCZOS)
            lienzo.paste(tesela, (int(round(tx * tam - encuadre.ox)), int(round(ty * tam - encuadre.oy))))
    else:
        lienzo = _fondo_esquematico(ancho, alto, u, estilo)

    dibujo = ImageDraw.Draw(lienzo, "RGBA")

    if capa == "completa":
        ancho_casing = max(7, int(round(15 * u)))
        ancho_linea = max(4, int(round(8 * u)))
        for trazado in trazados:
            if trazado["continuo"]:
                _dibujar_polilinea(dibujo, trazado["puntos"], (255, 255, 255, 245), ancho_casing)
        for trazado in trazados:
            if trazado["continuo"]:
                _dibujar_polilinea(dibujo, trazado["puntos"], (*trazado["color_rgb"], 255), ancho_linea)
            else:
                _linea_discontinua(
                    dibujo,
                    trazado["puntos"],
                    (*trazado["color_rgb"], 255),
                    ancho_linea,
                    largo_trazo=18 * k,
                    hueco=13 * k,
                )

        borde = max(2, int(round(3.5 * u)))
        for marcador in marcadores:
            (ax, ay), (cx, cy) = marcador["ancla"], marcador["centro"]
            if math.hypot(cx - ax, cy - ay) > 2.0:
                dibujo.line([(ax, ay), (cx, cy)], fill=(255, 255, 255, 235), width=max(2, borde - 1))

        if marcadores:
            fuente_marca = _fuente(True, int(round(marcadores[0]["radio"] * 1.06)))
            for marcador in marcadores:
                cx, cy = marcador["centro"]
                radio = marcador["radio"]
                dibujo.ellipse(
                    [cx - radio + 2, cy - radio + 4, cx + radio + 2, cy + radio + 4],
                    fill=(20, 20, 20, 80),
                )
                dibujo.ellipse([cx - radio, cy - radio, cx + radio, cy + radio], fill=(255, 255, 255, 255))
                r_interno = radio - borde
                dibujo.ellipse(
                    [cx - r_interno, cy - r_interno, cx + r_interno, cy + r_interno],
                    fill=(*marcador["color_rgb"], 255),
                )
                if etiquetas == "ninguna":
                    continue
                try:
                    dibujo.text(
                        (cx, cy - 1), marcador["texto"], font=fuente_marca, fill=(255, 255, 255, 255), anchor="mm"
                    )
                except (ValueError, TypeError):
                    caja = dibujo.textbbox((0, 0), marcador["texto"], font=fuente_marca)
                    ancho_t, alto_t = caja[2] - caja[0], caja[3] - caja[1]
                    dibujo.text(
                        (cx - ancho_t / 2 - caja[0], cy - alto_t / 2 - caja[1]),
                        marcador["texto"],
                        font=fuente_marca,
                        fill=(255, 255, 255, 255),
                    )

            if etiquetas == "nombres":
                fuente_etiqueta = _fuente(True, max(12, int(round(15 * u))))
                relleno_x = 7.5 * u
                relleno_y = 4.8 * u
                for marcador in marcadores:
                    x, y, ancho_caja, alto_caja, nombre, caja_texto = _caja_etiqueta_png(
                        dibujo, marcador, encuadre, fuente_etiqueta, relleno_x, relleno_y, 7 * u
                    )
                    dibujo.rounded_rectangle(
                        [x, y, x + ancho_caja, y + alto_caja],
                        radius=max(5, int(round(8 * u))),
                        fill=(255, 255, 255, 240),
                        outline=(*borde_rgb, 255),
                        width=1,
                    )
                    dibujo.text(
                        (x + relleno_x - caja_texto[0], y + relleno_y - caja_texto[1]),
                        nombre,
                        font=fuente_etiqueta,
                        fill=(*tinta_rgb, 255),
                    )

    # Barra de escala
    escala = _datos_escala(encuadre)
    margen = escala["margen"]
    fuente_escala = _fuente(True, escala["fuente_tamano"])
    caja_escala = dibujo.textbbox((0, 0), escala["etiqueta"], font=fuente_escala)
    ancho_texto = caja_escala[2] - caja_escala[0]
    barra_px = escala["barra_px"]
    ancho_caja = int(max(barra_px, ancho_texto) + 30 * u)
    x_caja = margen
    y_caja = escala["y_caja"]
    alto_caja = escala["alto_caja"]
    dibujo.rounded_rectangle(
        [x_caja, y_caja, x_caja + ancho_caja, y_caja + alto_caja],
        radius=max(8, int(12 * u)),
        fill=(255, 255, 255, 242),
        outline=(*borde_rgb, 255),
        width=1,
    )
    x_barra = x_caja + int(round(14 * u))
    y_barra = y_caja + alto_caja - int(round(15 * u))
    grosor = escala["grosor"]
    dibujo.line([(x_barra, y_barra), (x_barra + barra_px, y_barra)], fill=(*tinta_rgb, 255), width=grosor)
    for x_tick in (x_barra, x_barra + barra_px):
        dibujo.line(
            [(x_tick, y_barra - int(round(6 * u))), (x_tick, y_barra + int(round(3 * u)))],
            fill=(*tinta_rgb, 255),
            width=max(2, grosor - 1),
        )
    dibujo.text((x_barra, y_caja + int(round(9 * u))), escala["etiqueta"], font=fuente_escala, fill=(*tinta_rgb, 255))

    # Atribución
    texto_atribucion = _fuente_atribucion(teselas.modo)
    fuente_atribucion = _fuente(False, max(11, int(round(16 * u))))
    caja_atr = dibujo.textbbox((0, 0), texto_atribucion, font=fuente_atribucion)
    ancho_atr = caja_atr[2] - caja_atr[0]
    alto_atr = caja_atr[3] - caja_atr[1]
    relleno_x = int(round(11 * u))
    relleno_y = int(round(7 * u))
    x_atr = ancho - margen - ancho_atr - 2 * relleno_x
    y_atr = alto - margen - alto_atr - 2 * relleno_y
    dibujo.rounded_rectangle(
        [x_atr, y_atr, x_atr + ancho_atr + 2 * relleno_x, y_atr + alto_atr + 2 * relleno_y],
        radius=max(6, int(round(9 * u))),
        fill=(255, 255, 255, 236),
    )
    dibujo.text(
        (x_atr + relleno_x - caja_atr[0], y_atr + relleno_y - caja_atr[1]),
        texto_atribucion,
        font=fuente_atribucion,
        fill=(*(_TINTA_GRIS_RGB if estilo == "gris" else _TINTA_RGB), 255),
    )

    # Norte
    r_norte = max(15, int(round(23 * u)))
    cx_norte = ancho - margen - r_norte
    cy_norte = margen + r_norte
    dibujo.ellipse(
        [cx_norte - r_norte, cy_norte - r_norte, cx_norte + r_norte, cy_norte + r_norte],
        fill=(255, 255, 255, 240),
        outline=(*borde_rgb, 255),
        width=1,
    )
    dibujo.polygon(
        [
            (cx_norte, cy_norte - int(round(13 * u))),
            (cx_norte + int(round(8 * u)), cy_norte + int(round(8 * u))),
            (cx_norte, cy_norte + int(round(3 * u))),
            (cx_norte - int(round(8 * u)), cy_norte + int(round(8 * u))),
        ],
        fill=(*tinta_rgb, 255),
    )
    return lienzo


# --------------------------------------------------------------------- SVG
def _f(valor: float) -> str:
    return f"{valor:.1f}".rstrip("0").rstrip(".")


def _tesela_para_svg(contenido: bytes, estilo: str) -> bytes:
    if estilo != "gris":
        return contenido
    with Image.open(BytesIO(contenido)) as original:
        gris = ImageOps.grayscale(original).convert("RGB")
    salida = BytesIO()
    gris.save(salida, format="PNG")
    return salida.getvalue()


def _svg_trazados(trazados: list[dict[str, Any]], u: float) -> list[str]:
    k = max(0.55, min(1.25, u))
    ancho_casing = max(7, int(round(15 * u)))
    ancho_linea = max(4, int(round(8 * u)))
    partes: list[str] = ['<g class="ruta" fill="none" stroke-linecap="round" stroke-linejoin="round">']
    for trazado in trazados:
        if not trazado["continuo"]:
            continue
        puntos_svg = " ".join(f"{_f(x)},{_f(y)}" for x, y in trazado["puntos"])
        partes.append(
            f'<polyline points="{puntos_svg}" stroke="#FFFFFF" stroke-opacity="0.96" stroke-width="{ancho_casing}"/>'
        )
    for trazado in trazados:
        puntos_svg = " ".join(f"{_f(x)},{_f(y)}" for x, y in trazado["puntos"])
        if trazado["continuo"]:
            partes.append(
                f'<polyline points="{puntos_svg}" stroke="{trazado["color"]}" stroke-width="{ancho_linea}"/>'
            )
        else:
            partes.append(
                f'<polyline points="{puntos_svg}" stroke="{trazado["color"]}" stroke-width="{ancho_linea}" '
                f'stroke-dasharray="{_f(18 * k)} {_f(13 * k)}"/>'
            )
    partes.append("</g>")
    return partes


def _svg_marcadores(encuadre: _Encuadre, marcadores: list[dict[str, Any]], etiquetas: str) -> list[str]:
    u = encuadre.u
    borde = max(2, int(round(3.5 * u)))
    partes: list[str] = ['<g class="paradas">']
    for marcador in marcadores:
        (ax, ay), (cx, cy) = marcador["ancla"], marcador["centro"]
        if math.hypot(cx - ax, cy - ay) > 2.0:
            partes.append(
                f'<line x1="{_f(ax)}" y1="{_f(ay)}" x2="{_f(cx)}" y2="{_f(cy)}" '
                f'stroke="#FFFFFF" stroke-opacity="0.92" stroke-width="{max(2, borde - 1)}"/>'
            )
    for marcador in marcadores:
        cx, cy = marcador["centro"]
        radio = marcador["radio"]
        r_interno = radio - borde
        tam_fuente = radio * 1.06
        partes.append("<g>")
        partes.append(
            f'<circle cx="{_f(cx + 2)}" cy="{_f(cy + 4)}" r="{radio}" fill="#141414" fill-opacity="0.3"/>'
        )
        partes.append(f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{radio}" fill="#FFFFFF"/>')
        partes.append(f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{r_interno}" fill="{marcador["color"]}"/>')
        if etiquetas != "ninguna":
            partes.append(
                f'<text x="{_f(cx)}" y="{_f(cy)}" text-anchor="middle" dy="0.35em" '
                f'font-family="{_FUENTE_SVG}" font-weight="700" font-size="{_f(tam_fuente)}" '
                f'fill="#FFFFFF">{html.escape(marcador["texto"])}</text>'
            )
        partes.append("</g>")
    partes.append("</g>")
    return partes


def _svg_etiquetas(
    encuadre: _Encuadre,
    marcadores: list[dict[str, Any]],
    estilo: str,
) -> list[str]:
    if not marcadores:
        return []
    u = encuadre.u
    tam = max(12, int(round(15 * u)))
    relleno_x = 7.5 * u
    relleno_y = 4.8 * u
    alto_caja = tam * 1.12 + 2 * relleno_y
    margen_seguridad = 7 * u
    tinta = COLOR_TINTA_GRIS if estilo == "gris" else COLOR_TINTA
    borde = "#D4D4D4" if estilo == "gris" else "#D9D2C5"
    partes: list[str] = ['<g class="etiquetas">']
    for marcador in marcadores:
        radio = marcador["radio"]
        cx, cy = marcador["centro"]
        nombre = limitar_texto(marcador.get("nombre") or "", 26) or marcador["texto"]
        ancho_texto = len(nombre) * tam * 0.57
        ancho_caja = ancho_texto + 2 * relleno_x
        x = cx + radio + 8 * u
        if x + ancho_caja > encuadre.ancho - margen_seguridad:
            x = cx - radio - 8 * u - ancho_caja
        x = max(margen_seguridad, min(x, encuadre.ancho - margen_seguridad - ancho_caja))
        y = max(margen_seguridad, min(cy - alto_caja / 2.0, encuadre.alto - margen_seguridad - alto_caja))
        partes.append(
            f'<rect x="{_f(x)}" y="{_f(y)}" width="{_f(ancho_caja)}" height="{_f(alto_caja)}" '
            f'rx="{_f(8 * u)}" fill="#FFFFFF" fill-opacity="0.94" stroke="{borde}" stroke-width="1"/>'
        )
        partes.append(
            f'<text x="{_f(x + relleno_x)}" y="{_f(y + relleno_y + tam * 0.84)}" font-family="{_FUENTE_SVG}" '
            f'font-weight="600" font-size="{tam}" fill="{tinta}">{html.escape(nombre)}</text>'
        )
    partes.append("</g>")
    return partes


def _svg_escala(encuadre: _Encuadre, estilo: str) -> list[str]:
    u = encuadre.u
    escala = _datos_escala(encuadre)
    margen = escala["margen"]
    tam_escala = escala["fuente_tamano"]
    ancho_texto = len(escala["etiqueta"]) * tam_escala * 0.6
    barra_px = escala["barra_px"]
    ancho_caja = max(barra_px, ancho_texto) + 30 * u
    x_caja = margen
    y_caja = escala["y_caja"]
    alto_caja = escala["alto_caja"]
    x_barra = x_caja + 14 * u
    y_barra = y_caja + alto_caja - 15 * u
    grosor = escala["grosor"]
    tinta = COLOR_TINTA_GRIS if estilo == "gris" else COLOR_TINTA
    borde = "#D4D4D4" if estilo == "gris" else "#D9D2C5"
    partes = [
        "<g>",
        f'<rect x="{_f(x_caja)}" y="{_f(y_caja)}" width="{_f(ancho_caja)}" height="{_f(alto_caja)}" '
        f'rx="{_f(12 * u)}" fill="#FFFFFF" fill-opacity="0.95" stroke="{borde}" stroke-width="1"/>',
        f'<line x1="{_f(x_barra)}" y1="{_f(y_barra)}" x2="{_f(x_barra + barra_px)}" y2="{_f(y_barra)}" '
        f'stroke="{tinta}" stroke-width="{grosor}"/>',
    ]
    for x_tick in (x_barra, x_barra + barra_px):
        partes.append(
            f'<line x1="{_f(x_tick)}" y1="{_f(y_barra - 6 * u)}" x2="{_f(x_tick)}" y2="{_f(y_barra + 3 * u)}" '
            f'stroke="{tinta}" stroke-width="{max(2, grosor - 1)}"/>'
        )
    partes.append(
        f'<text x="{_f(x_barra)}" y="{_f(y_caja + 9 * u + tam_escala * 0.82)}" font-family="{_FUENTE_SVG}" '
        f'font-weight="700" font-size="{tam_escala}" fill="{tinta}">{html.escape(escala["etiqueta"])}</text>'
    )
    partes.append("</g>")
    return partes


def _svg_atribucion(encuadre: _Encuadre, modo: str, estilo: str) -> list[str]:
    u = encuadre.u
    margen = int(round(26 * u))
    texto_atribucion = _fuente_atribucion(modo)
    tam_atr = max(11, int(round(16 * u)))
    ancho_atr = len(texto_atribucion) * tam_atr * 0.53
    relleno_x = 11 * u
    relleno_y = 7 * u
    alto_atr = tam_atr * 0.95
    x_atr = encuadre.ancho - margen - ancho_atr - 2 * relleno_x
    y_atr = encuadre.alto - margen - alto_atr - 2 * relleno_y
    tinta = "#333333" if estilo == "gris" else "#262B38"
    return [
        f'<rect x="{_f(x_atr)}" y="{_f(y_atr)}" width="{_f(ancho_atr + 2 * relleno_x)}" '
        f'height="{_f(alto_atr + 2 * relleno_y)}" rx="{_f(9 * u)}" fill="#FFFFFF" fill-opacity="0.93"/>',
        f'<text x="{_f(x_atr + relleno_x)}" y="{_f(y_atr + relleno_y + tam_atr * 0.8)}" font-family="{_FUENTE_SVG}" '
        f'font-size="{tam_atr}" fill="{tinta}">{html.escape(texto_atribucion)}</text>',
    ]


def _svg_norte(encuadre: _Encuadre, estilo: str) -> list[str]:
    u = encuadre.u
    margen = int(round(26 * u))
    tinta = COLOR_TINTA_GRIS if estilo == "gris" else COLOR_TINTA
    borde = "#D4D4D4" if estilo == "gris" else "#D9D2C5"
    r_norte = max(15, int(round(23 * u)))
    cx_norte = encuadre.ancho - margen - r_norte
    cy_norte = margen + r_norte
    return [
        f'<circle cx="{_f(cx_norte)}" cy="{_f(cy_norte)}" r="{r_norte}" fill="#FFFFFF" fill-opacity="0.94" '
        f'stroke="{borde}" stroke-width="1"/>',
        f'<polygon points="{_f(cx_norte)},{_f(cy_norte - 13 * u)} {_f(cx_norte + 8 * u)},{_f(cy_norte + 8 * u)} '
        f'{_f(cx_norte)},{_f(cy_norte + 3 * u)} {_f(cx_norte - 8 * u)},{_f(cy_norte + 8 * u)}" fill="{tinta}"/>',
    ]


def _pintar_svg(
    encuadre: _Encuadre,
    teselas: _Teselas,
    trazados: list[dict[str, Any]],
    marcadores: list[dict[str, Any]],
    *,
    capa: str,
    etiquetas: str,
    estilo: str,
) -> str:
    ancho, alto, u = encuadre.ancho, encuadre.alto, encuadre.u
    partes: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{ancho}" height="{alto}" viewBox="0 0 {ancho} {alto}" role="img" '
        'aria-label="Mapa de la ruta del viaje">'
    ]

    if teselas.modo == "teselas":
        n = 2 ** encuadre.zoom
        tam = 256.0 * encuadre.escala
        lado = int(round(tam))
        fondo = "#E9EDF0" if estilo == "color" else "#ECECEC"
        partes.append(f'<rect width="{ancho}" height="{alto}" fill="{fondo}"/>')
        partes.append('<g class="teselas">')
        for tx, ty in teselas.crudas:
            _estado, contenido = teselas.resultados[(tx % n, ty)]
            if contenido is None:
                continue
            x = int(round(tx * tam - encuadre.ox))
            y = int(round(ty * tam - encuadre.oy))
            b64 = base64.b64encode(_tesela_para_svg(contenido, estilo)).decode("ascii")
            partes.append(
                f'<image x="{x}" y="{y}" width="{lado}" height="{lado}" preserveAspectRatio="none" '
                f'xlink:href="data:image/png;base64,{b64}"/>'
            )
        partes.append("</g>")
    else:
        _fondo, rejilla, _borde = _colores_colores(estilo)
        fondo_hex = "#F4F4F5" if estilo == "gris" else "#F7F3EB"
        rejilla_hex = "#E2E2E2" if estilo == "gris" else "#E8E0D2"
        partes.append(f'<rect width="{ancho}" height="{alto}" fill="{fondo_hex}"/>')
        paso = max(48, int(round(92 * u)))
        partes.append(f'<g stroke="{rejilla_hex}" stroke-width="1" fill="none">')
        for x in range(-alto, ancho + alto, paso):
            partes.append(f'<line x1="{x}" y1="0" x2="{x + alto}" y2="{alto}"/>')
        for x in range(0, ancho + alto, paso):
            partes.append(f'<line x1="{x}" y1="0" x2="{x - alto}" y2="{alto}"/>')
        partes.append("</g>")

    if capa == "completa":
        partes.extend(_svg_trazados(trazados, u))
        partes.extend(_svg_marcadores(encuadre, marcadores, etiquetas))
        if etiquetas == "nombres":
            partes.extend(_svg_etiquetas(encuadre, marcadores, estilo))

    partes.extend(_svg_escala(encuadre, estilo))
    partes.extend(_svg_atribucion(encuadre, teselas.modo, estilo))
    partes.extend(_svg_norte(encuadre, estilo))
    partes.append("</svg>")
    return "\n".join(partes) + "\n"


def _pintar_ruta_transparente_svg(
    encuadre: _Encuadre,
    trazados: list[dict[str, Any]],
    marcadores: list[dict[str, Any]],
    *,
    etiquetas: str,
    estilo: str,
) -> str:
    ancho, alto = encuadre.ancho, encuadre.alto
    partes: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{ancho}" height="{alto}" viewBox="0 0 {ancho} {alto}" role="img" '
        'aria-label="Ruta del viaje" class="ruta-transparente" '
        'data-atribucion="Rutas y datos © OpenStreetMap contributors (ODbL)">',
        "<desc>Ruta vectorial transparente del viaje. Datos de rutas: OSRM / OpenStreetMap; "
        "atribución requerida: © OpenStreetMap contributors.</desc>",
    ]
    partes.extend(_svg_trazados(trazados, encuadre.u))
    partes.extend(_svg_marcadores(encuadre, marcadores, etiquetas))
    if etiquetas == "nombres":
        partes.extend(_svg_etiquetas(encuadre, marcadores, estilo))
    partes.append("</svg>")
    return "\n".join(partes) + "\n"


# --------------------------------------------------------------------- API
def _validar_opciones_mapa(
    *,
    capa: str,
    etiquetas: str,
    estilo: str,
    ancho: int,
    alto: int,
) -> None:
    if capa not in CAPAS_MAPA:
        raise ValueError(f"Capa de mapa no válida: «{capa}». Usa «completa» o «base».")
    if etiquetas not in ETIQUETAS_MAPA:
        raise ValueError(f"Etiquetas no válidas: «{etiquetas}». Usa «numeros», «nombres» o «ninguna».")
    if estilo not in ESTILOS_MAPA:
        raise ValueError(f"Estilo no válido: «{estilo}». Usa «color» o «gris».")
    if ancho < 320 or alto < 240:
        raise ValueError("El mapa debe medir al menos 320 × 240 píxeles.")


def _guardar_png(lienzo: Image.Image, ruta_salida: Path) -> None:
    ruta_salida.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporal = tempfile.mkstemp(dir=str(ruta_salida.parent), prefix=".mapa-", suffix=".png")
    os.close(descriptor)
    try:
        lienzo.save(temporal, format="PNG", optimize=True)
        os.replace(temporal, ruta_salida)
    finally:
        if os.path.exists(temporal):
            try:
                os.remove(temporal)
            except OSError:
                pass


def generar_mapa(
    ruta_salida: Path,
    paradas: list[dict[str, Any]],
    tramos: list[dict[str, Any]],
    servicio: ServicioRed,
    *,
    formato: str = "png",
    ancho: int = 2000,
    alto: int = 1250,
    por_dia: bool = True,
    dias_color: list[int] | None = None,
    capa: str = "completa",
    etiquetas: str = "numeros",
    estilo: str = "color",
) -> dict[str, Any]:
    """Genera un mapa PNG o SVG con la ruta y las paradas (o solo la capa base).

    - ``capa="completa"``: cartografía + ruta + paradas + escala/norte/atribución.
    - ``capa="base"``: cartografía + escala/norte/atribución, sin ruta ni paradas.
    - ``etiquetas``: ``numeros``, ``nombres`` (número + nombre) o ``ninguna``.
    - ``estilo``: ``color`` o ``gris``.
    - El resultado incluye ``proyeccion`` con las posiciones en píxeles de cada
      parada para superponer etiquetas o chinchetas propias sobre el mapa.

    No incluye títulos, marcos ni maquetación: eso pertenece a quien compone el PDF.
    Si no se pueden obtener las teselas, se dibuja un mapa esquemático.
    """
    formato = (formato or "png").strip().lower()
    if formato not in FORMATOS_MAPA:
        raise ValueError(f"Formato de mapa no válido: «{formato}». Usa «png» o «svg».")
    _validar_opciones_mapa(capa=capa, etiquetas=etiquetas, estilo=estilo, ancho=ancho, alto=alto)
    ancho, alto = int(ancho), int(alto)

    coordenadas = _validar_paradas_y_tramos(paradas, tramos)
    encuadre = _calcular_encuadre(coordenadas, ancho, alto)
    proyeccion = _proyeccion_publica(encuadre, paradas)
    avisos: list[str] = []
    teselas = _recolectar_teselas(servicio, encuadre, avisos)

    dias = list(dias_color) if dias_color is not None else dias_ordenados(paradas, tramos)
    colores_hex = {dia: color_dia(dia, dias, por_dia, estilo=estilo) for dia in dias}
    _paleta, acento, _tinta = paleta_estilo(estilo)
    if capa == "completa":
        trazados = _trazados_px(tramos, encuadre, colores_hex, acento=acento)
        marcadores = _colocar_marcadores(paradas, encuadre, colores_hex, estilo=estilo)
    else:
        trazados = []
        marcadores = []

    ruta_salida = Path(ruta_salida)
    try:
        ruta_salida.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ValueError(f"No se pudo crear la carpeta de salida «{ruta_salida.parent}»: {exc}") from exc

    if formato == "png":
        lienzo = _pintar_png(
            encuadre, teselas, trazados, marcadores, capa=capa, etiquetas=etiquetas, estilo=estilo
        )
        _guardar_png(lienzo, ruta_salida)
    else:
        svg = _pintar_svg(
            encuadre, teselas, trazados, marcadores, capa=capa, etiquetas=etiquetas, estilo=estilo
        )
        escribir_bytes_atomico(ruta_salida, svg.encode("utf-8"))

    return {
        "ok": True,
        "salida": str(ruta_salida),
        "formato": formato,
        "capa": capa,
        "etiquetas": etiquetas if capa == "completa" else "ninguna",
        "estilo": estilo,
        "modo": teselas.modo,
        "ancho": ancho,
        "alto": alto,
        "zoom": encuadre.zoom,
        "escala": round(encuadre.escala, 4),
        "proyeccion": proyeccion,
        "teselas": teselas.teselas,
        "teselas_cache": teselas.cache,
        "teselas_descargadas": teselas.descargadas,
        "avisos": deduplicar(avisos),
    }


def generar_ruta_svg(
    ruta_salida: Path,
    paradas: list[dict[str, Any]],
    tramos: list[dict[str, Any]],
    *,
    ancho: int = 2000,
    alto: int = 1250,
    por_dia: bool = True,
    dias_color: list[int] | None = None,
    etiquetas: str = "numeros",
    estilo: str = "color",
) -> dict[str, Any]:
    """Genera un SVG transparente con solo la ruta y las paradas (sin teselas ni fondo).

    No descarga teselas ni usa la caché de red. Incluye la atribución en
    ``data-atribucion`` y en ``<desc>``; quien publique el PDF debe conservarla.
    """
    if etiquetas not in ETIQUETAS_MAPA:
        raise ValueError(f"Etiquetas no válidas: «{etiquetas}». Usa «numeros», «nombres» o «ninguna».")
    if estilo not in ESTILOS_MAPA:
        raise ValueError(f"Estilo no válido: «{estilo}». Usa «color» o «gris».")
    if ancho < 320 or alto < 240:
        raise ValueError("El mapa debe medir al menos 320 × 240 píxeles.")
    ancho, alto = int(ancho), int(alto)

    coordenadas = _validar_paradas_y_tramos(paradas, tramos)
    encuadre = _calcular_encuadre(coordenadas, ancho, alto)
    proyeccion = _proyeccion_publica(encuadre, paradas)
    dias = list(dias_color) if dias_color is not None else dias_ordenados(paradas, tramos)
    colores_hex = {dia: color_dia(dia, dias, por_dia, estilo=estilo) for dia in dias}
    _paleta, acento, _tinta = paleta_estilo(estilo)
    trazados = _trazados_px(tramos, encuadre, colores_hex, acento=acento)
    marcadores = _colocar_marcadores(paradas, encuadre, colores_hex, estilo=estilo)
    svg = _pintar_ruta_transparente_svg(encuadre, trazados, marcadores, etiquetas=etiquetas, estilo=estilo)

    ruta_salida = Path(ruta_salida)
    try:
        ruta_salida.parent.mkdir(parents=True, exist_ok=True)
        escribir_bytes_atomico(ruta_salida, svg.encode("utf-8"))
    except OSError as exc:
        raise ValueError(f"No se pudo escribir la ruta SVG en «{ruta_salida}»: {exc}") from exc

    return {
        "ok": True,
        "salida": str(ruta_salida),
        "formato": "svg",
        "tipo": "ruta",
        "capa": "solo_ruta",
        "etiquetas": etiquetas,
        "estilo": estilo,
        "ancho": ancho,
        "alto": alto,
        "zoom": encuadre.zoom,
        "escala": round(encuadre.escala, 4),
        "proyeccion": proyeccion,
        "avisos": [],
    }
