"""Utilidades de formato para textos, números, fechas y duraciones."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

MESES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)

DIAS_SEMANA = (
    "lunes",
    "martes",
    "miércoles",
    "jueves",
    "viernes",
    "sábado",
    "domingo",
)

SIMBOLOS_MONEDA = {"EUR": "€", "USD": "US$", "GBP": "£", "JPY": "¥", "CHF": "CHF"}


def numero_es(valor: float, decimales: int = 2) -> str:
    """Formatea un número con separador de miles y coma decimal al estilo español."""
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def formato_distancia(metros: float | None) -> str:
    """Devuelve una distancia legible en metros o kilómetros."""
    if metros is None:
        return "—"
    metros = max(0.0, float(metros))
    if metros < 1000:
        return f"{numero_es(metros, 0)} m"
    km = metros / 1000.0
    if km < 100:
        return f"{numero_es(km, 1)} km"
    return f"{numero_es(km, 0)} km"


def formato_duracion(segundos: float | None) -> str:
    """Devuelve una duración legible a partir de segundos."""
    if segundos is None:
        return "—"
    minutos = max(0, int(round(float(segundos) / 60.0)))
    if minutos < 60:
        return f"{minutos} min"
    horas, mins = divmod(minutos, 60)
    if horas >= 24:
        dias, horas = divmod(horas, 24)
        if horas:
            return f"{dias} d {horas} h"
        return f"{dias} d"
    if mins == 0:
        return f"{horas} h"
    return f"{horas} h {mins:02d} min"


def formato_dinero(importe: float, moneda: str = "EUR") -> str:
    """Formatea un importe con el símbolo de la moneda indicada."""
    simbolo = SIMBOLOS_MONEDA.get(moneda.upper(), moneda.upper())
    return f"{numero_es(importe, 2)} {simbolo}"


def fecha_larga(valor: date) -> str:
    """Ejemplo: '10 de abril de 2026'."""
    return f"{valor.day} de {MESES[valor.month - 1]} de {valor.year}"


def fecha_con_dia_semana(valor: date) -> str:
    """Ejemplo: 'viernes, 10 de abril de 2026'."""
    return f"{DIAS_SEMANA[valor.weekday()]}, {fecha_larga(valor)}"


def rango_fechas(inicio: date, fin: date) -> str:
    """Formatea un rango de fechas de forma compacta en español."""
    if inicio == fin:
        return fecha_larga(inicio)
    if inicio.year != fin.year:
        return f"{fecha_larga(inicio)} – {fecha_larga(fin)}"
    if inicio.month != fin.month:
        return f"{inicio.day} de {MESES[inicio.month - 1]} – {fecha_larga(fin)}"
    return f"{inicio.day}–{fin.day} de {MESES[fin.month - 1]} de {fin.year}"


def slugificar(texto: str) -> str:
    """Convierte un texto en un identificador o nombre de archivo seguro."""
    normalizado = unicodedata.normalize("NFKD", texto)
    sin_tildes = "".join(c for c in normalizado if not unicodedata.combining(c))
    limpio = re.sub(r"[^a-zA-Z0-9]+", "-", sin_tildes).strip("-").lower()
    return limpio or "viaje"


def normalizar_textos(valor: Any) -> list[str]:
    """Convierte una cadena o lista de cadenas en una lista de líneas no vacías."""
    if valor is None:
        return []
    if isinstance(valor, str):
        elementos = [valor]
    elif isinstance(valor, (list, tuple)):
        elementos = list(valor)
    else:
        return []
    salida: list[str] = []
    for elemento in elementos:
        if not isinstance(elemento, str):
            continue
        for linea in elemento.splitlines():
            texto = linea.strip()
            texto = re.sub(r"^[-*•·]\s+", "", texto).strip()
            if texto:
                salida.append(texto)
    return salida


def sha256_texto(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def sha256_archivo(ruta: Path) -> str:
    resumen = hashlib.sha256()
    with ruta.open("rb") as archivo:
        for bloque in iter(lambda: archivo.read(65536), b""):
            resumen.update(bloque)
    return resumen.hexdigest()


def escribir_json_atomico(ruta: Path, datos: Any) -> None:
    """Escribe JSON UTF-8 de forma atómica, creando el directorio si hace falta."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporal = tempfile.mkstemp(dir=str(ruta.parent), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump(datos, archivo, ensure_ascii=False, indent=2)
            archivo.write("\n")
        os.replace(temporal, ruta)
    finally:
        if os.path.exists(temporal):
            try:
                os.remove(temporal)
            except OSError:
                pass


def escribir_bytes_atomico(ruta: Path, datos: bytes) -> None:
    """Escribe bytes de forma atómica, creando el directorio si hace falta."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporal = tempfile.mkstemp(dir=str(ruta.parent), prefix=".tmp-")
    try:
        with os.fdopen(descriptor, "wb") as archivo:
            archivo.write(datos)
        os.replace(temporal, ruta)
    finally:
        if os.path.exists(temporal):
            try:
                os.remove(temporal)
            except OSError:
                pass


def deduplicar(elementos: list[str]) -> list[str]:
    """Elimina duplicados preservando el orden."""
    vistos: set[str] = set()
    salida: list[str] = []
    for elemento in elementos:
        if elemento not in vistos:
            vistos.add(elemento)
            salida.append(elemento)
    return salida


def limitar_texto(texto: str, maximo: int) -> str:
    texto = " ".join(texto.split())
    if len(texto) <= maximo:
        return texto
    return texto[: max(0, maximo - 1)].rstrip() + "…"


def distancia_haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia ortodrómica en metros entre dos coordenadas."""
    radio_tierra = 6371008.8
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * radio_tierra * math.asin(min(1.0, math.sqrt(a)))
