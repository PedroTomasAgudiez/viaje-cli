"""Modelo de datos y validación del archivo de viaje."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from .errores import ErrorValidacion
from .formato import normalizar_textos

PERFILES = ("coche", "a_pie", "bici")
ETIQUETAS_PERFIL = {"coche": "Coche", "a_pie": "A pie", "bici": "Bicicleta"}
ALIAS_PERFIL = {
    "coche": "coche",
    "auto": "coche",
    "car": "coche",
    "driving": "coche",
    "a_pie": "a_pie",
    "a pie": "a_pie",
    "pie": "a_pie",
    "caminando": "a_pie",
    "walking": "a_pie",
    "foot": "a_pie",
    "bici": "bici",
    "bicicleta": "bici",
    "bike": "bici",
    "cycling": "bici",
}

_CLAVES_VIAJE = {
    "version",
    "titulo",
    "subtitulo",
    "descripcion",
    "zona",
    "fechas",
    "perfil",
    "viajeros",
    "moneda",
    "paradas",
    "dias",
    "presupuesto",
    "notas",
    "checklist",
}
_CLAVES_PARADA = {
    "id",
    "nombre",
    "consulta",
    "direccion",
    "lat",
    "lon",
    "dia",
    "llegada",
    "salida",
    "notas",
    "como_llegar",
    "web",
    "coste",
    "categoria",
}
_CLAVES_DIA = {"numero", "titulo", "fecha", "notas", "alojamiento"}
_CLAVES_ALOJAMIENTO = {"nombre", "direccion", "notas"}
_CLAVES_GASTO = {"concepto", "importe", "categoria", "nota", "por_persona"}
_RE_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_RE_HORA = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_RE_MONEDA = re.compile(r"^[A-Za-z]{3}$")


@dataclass
class Fechas:
    inicio: date
    fin: date


@dataclass
class Parada:
    id: str
    nombre: str
    consulta: str | None = None
    direccion: str | None = None
    lat: float | None = None
    lon: float | None = None
    dia: int = 1
    llegada: str | None = None
    salida: str | None = None
    notas: list[str] = field(default_factory=list)
    como_llegar: str | None = None
    web: str | None = None
    coste: float | None = None
    categoria: str | None = None
    indice: int = 0
    orden: int = 0

    @property
    def tiene_coordenadas(self) -> bool:
        return self.lat is not None and self.lon is not None

    @property
    def horario(self) -> str:
        if self.llegada and self.salida:
            return f"{self.llegada} – {self.salida}"
        if self.llegada:
            return f"Desde las {self.llegada}"
        if self.salida:
            return f"Hasta las {self.salida}"
        return ""


@dataclass
class Alojamiento:
    nombre: str
    direccion: str | None = None
    notas: list[str] = field(default_factory=list)


@dataclass
class Dia:
    numero: int
    titulo: str | None = None
    fecha: date | None = None
    notas: list[str] = field(default_factory=list)
    alojamiento: Alojamiento | None = None


@dataclass
class Gasto:
    concepto: str
    importe: float
    categoria: str = "General"
    nota: str | None = None
    por_persona: bool = False

    def total(self, viajeros: int) -> float:
        return self.importe * (viajeros if self.por_persona else 1)


@dataclass
class Viaje:
    titulo: str
    subtitulo: str | None = None
    descripcion: str | None = None
    zona: str | None = None
    fechas: Fechas | None = None
    perfil: str = "coche"
    viajeros: int = 1
    moneda: str = "EUR"
    paradas: list[Parada] = field(default_factory=list)
    dias: list[Dia] = field(default_factory=list)
    presupuesto: list[Gasto] = field(default_factory=list)
    notas: list[str] = field(default_factory=list)
    checklist: list[str] = field(default_factory=list)

    def paradas_de_dia(self, numero: int) -> list[Parada]:
        return [p for p in self.paradas if p.dia == numero]

    def dia_por_numero(self, numero: int) -> Dia | None:
        for dia in self.dias:
            if dia.numero == numero:
                return dia
        return None

    def parada_por_id(self, identificador: str) -> Parada | None:
        for parada in self.paradas:
            if parada.id == identificador:
                return parada
        return None

    @property
    def total_presupuesto(self) -> float:
        return sum(g.total(self.viajeros) for g in self.presupuesto)

    def consulta_para(self, parada: Parada) -> str | None:
        """Devuelve la consulta de geocodificación de una parada, o None si ya tiene coordenadas."""
        if parada.tiene_coordenadas:
            return None
        if parada.consulta:
            return parada.consulta.strip()
        base = parada.nombre.strip()
        if self.zona and self.zona.strip().lower() not in base.lower():
            return f"{base}, {self.zona.strip()}"
        return base


class _Validador:
    def __init__(self) -> None:
        self.errores: list[dict[str, str | None]] = []
        self.avisos: list[str] = []

    def error(self, campo: str | None, mensaje: str) -> None:
        self.errores.append({"campo": campo, "mensaje": mensaje})

    def aviso(self, mensaje: str) -> None:
        if mensaje not in self.avisos:
            self.avisos.append(mensaje)

    def claves_desconocidas(self, datos: dict[str, Any], permitidas: set[str], prefijo: str) -> None:
        for clave in datos:
            if clave not in permitidas:
                campo = f"{prefijo}.{clave}" if prefijo else str(clave)
                lista = ", ".join(f"«{c}»" for c in sorted(permitidas))
                self.error(campo, f"Campo desconocido. Campos permitidos: {lista}.")


def _es_numero(valor: Any) -> bool:
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def _es_entero(valor: Any) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _texto_obligatorio(v: _Validador, datos: dict[str, Any], clave: str, campo: str) -> str:
    valor = datos.get(clave)
    if not isinstance(valor, str) or not valor.strip():
        v.error(campo, "Es obligatorio y debe ser texto no vacío.")
        return ""
    return valor.strip()


def _texto_opcional(v: _Validador, datos: dict[str, Any], clave: str, campo: str) -> str | None:
    valor = datos.get(clave)
    if valor is None:
        return None
    if not isinstance(valor, str):
        v.error(campo, "Debe ser texto.")
        return None
    limpio = valor.strip()
    return limpio or None


def _leer_textos(v: _Validador, valor: Any, campo: str) -> list[str]:
    if valor is None:
        return []
    if isinstance(valor, str):
        return normalizar_textos(valor)
    if isinstance(valor, list):
        for indice, elemento in enumerate(valor):
            if not isinstance(elemento, str):
                v.error(f"{campo}[{indice}]", "Cada elemento debe ser texto.")
        return normalizar_textos([e for e in valor if isinstance(e, str)])
    v.error(campo, "Debe ser texto o una lista de textos.")
    return []


def _normalizar_perfil(valor: Any, v: _Validador, campo: str) -> str:
    if valor is None:
        return "coche"
    if not isinstance(valor, str):
        v.error(campo, "Debe ser «coche», «a_pie» o «bici».")
        return "coche"
    perfil = ALIAS_PERFIL.get(valor.strip().lower())
    if perfil is None:
        v.error(campo, f"Perfil «{valor}» no reconocido. Usa «coche», «a_pie» o «bici».")
        return "coche"
    return perfil


def _normalizar_hora(valor: Any, v: _Validador, campo: str) -> str | None:
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        v.error(campo, 'Debe ser una hora en formato HH:MM entre comillas, por ejemplo "09:00".')
        return None
    if not isinstance(valor, str):
        v.error(campo, 'Debe ser una hora en formato HH:MM, por ejemplo "09:00".')
        return None
    coincidencia = _RE_HORA.match(valor.strip())
    if not coincidencia:
        v.error(campo, f'Hora «{valor}» no válida. Usa el formato HH:MM, por ejemplo "09:00".')
        return None
    return f"{int(coincidencia.group(1)):02d}:{coincidencia.group(2)}"


def _normalizar_fecha(valor: Any, v: _Validador, campo: str) -> date | None:
    if valor is None:
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, str):
        try:
            return date.fromisoformat(valor.strip())
        except ValueError:
            pass
    v.error(campo, f'Fecha «{valor}» no válida. Usa el formato AAAA-MM-DD, por ejemplo "2026-04-10".')
    return None


def _parsear_fechas(v: _Validador, datos: dict[str, Any]) -> Fechas | None:
    valor = datos.get("fechas")
    if valor is None:
        return None
    if not isinstance(valor, dict):
        v.error("fechas", "Debe ser un objeto con «inicio» y «fin».")
        return None
    v.claves_desconocidas(valor, {"inicio", "fin"}, "fechas")
    inicio = _normalizar_fecha(valor.get("inicio"), v, "fechas.inicio")
    fin = _normalizar_fecha(valor.get("fin"), v, "fechas.fin")
    if valor.get("inicio") is None:
        v.error("fechas.inicio", "Es obligatorio si se indica «fechas».")
    if valor.get("fin") is None:
        v.error("fechas.fin", "Es obligatorio si se indica «fechas».")
    if inicio and fin:
        if inicio > fin:
            v.error("fechas.fin", "La fecha de fin no puede ser anterior a la de inicio.")
            return None
        return Fechas(inicio=inicio, fin=fin)
    return None


def _parsear_paradas(v: _Validador, datos: dict[str, Any]) -> list[Parada]:
    valor = datos.get("paradas")
    if not isinstance(valor, list) or not valor:
        v.error("paradas", "Es obligatorio y debe ser una lista con al menos una parada.")
        return []

    ids_explicitos: set[str] = set()
    for indice, elemento in enumerate(valor):
        campo = f"paradas[{indice}]"
        if not isinstance(elemento, dict):
            v.error(campo, "Cada parada debe ser un objeto.")
            continue
        v.claves_desconocidas(elemento, _CLAVES_PARADA, campo)
        if "id" in elemento:
            identificador = elemento["id"]
            if not isinstance(identificador, str) or not _RE_ID.match(identificador.strip()):
                v.error(
                    f"{campo}.id",
                    "Debe usar solo minúsculas, números, guiones o guiones bajos (por ejemplo «alhambra»).",
                )
            elif identificador.strip() in ids_explicitos:
                v.error(f"{campo}.id", f"El id «{identificador.strip()}» está repetido.")
            else:
                ids_explicitos.add(identificador.strip())

    usados = set(ids_explicitos)
    contador_auto = 1
    paradas: list[Parada] = []
    for indice, elemento in enumerate(valor):
        campo = f"paradas[{indice}]"
        if not isinstance(elemento, dict):
            continue

        identificador = elemento.get("id")
        if isinstance(identificador, str) and _RE_ID.match(identificador.strip()):
            id_final = identificador.strip()
        else:
            while f"parada-{contador_auto}" in usados:
                contador_auto += 1
            id_final = f"parada-{contador_auto}"
            usados.add(id_final)
            contador_auto += 1

        nombre = _texto_obligatorio(v, elemento, "nombre", f"{campo}.nombre")
        consulta = _texto_opcional(v, elemento, "consulta", f"{campo}.consulta")
        direccion = _texto_opcional(v, elemento, "direccion", f"{campo}.direccion")

        lat = elemento.get("lat")
        lon = elemento.get("lon")
        lat_valida: float | None = None
        lon_valida: float | None = None
        if (lat is None) != (lon is None):
            v.error(campo, "Debes indicar «lat» y «lon» juntos, o ninguno de los dos.")
        elif lat is not None and lon is not None:
            if not _es_numero(lat) or not (-90 <= float(lat) <= 90):
                v.error(f"{campo}.lat", "Debe ser un número entre -90 y 90.")
            else:
                lat_valida = float(lat)
            if not _es_numero(lon) or not (-180 <= float(lon) <= 180):
                v.error(f"{campo}.lon", "Debe ser un número entre -180 y 180.")
            elif lat_valida is not None:
                lon_valida = float(lon)

        dia_valor = elemento.get("dia", 1)
        dia = 1
        if not _es_entero(dia_valor) or dia_valor < 1:
            v.error(f"{campo}.dia", "Debe ser un número entero mayor o igual que 1.")
        else:
            dia = int(dia_valor)

        llegada = _normalizar_hora(elemento.get("llegada"), v, f"{campo}.llegada")
        salida = _normalizar_hora(elemento.get("salida"), v, f"{campo}.salida")
        notas = _leer_textos(v, elemento.get("notas"), f"{campo}.notas")
        como_llegar = _texto_opcional(v, elemento, "como_llegar", f"{campo}.como_llegar")
        web = _texto_opcional(v, elemento, "web", f"{campo}.web")
        if web and web.lower().startswith("www."):
            web = "https://" + web
        categoria = _texto_opcional(v, elemento, "categoria", f"{campo}.categoria")

        coste_valor = elemento.get("coste")
        coste: float | None = None
        if coste_valor is not None:
            if not _es_numero(coste_valor) or float(coste_valor) < 0:
                v.error(f"{campo}.coste", "Debe ser un número mayor o igual que 0.")
            else:
                coste = float(coste_valor)

        if lat_valida is None and lon_valida is None and not consulta and not nombre:
            v.error(campo, "Indica «consulta», «lat»/«lon» o un «nombre» para poder localizarla.")

        paradas.append(
            Parada(
                id=id_final,
                nombre=nombre or id_final,
                consulta=consulta,
                direccion=direccion,
                lat=lat_valida,
                lon=lon_valida,
                dia=dia,
                llegada=llegada,
                salida=salida,
                notas=notas,
                como_llegar=como_llegar,
                web=web,
                coste=coste,
                categoria=categoria,
                orden=indice,
            )
        )
    return paradas


def _parsear_alojamiento(v: _Validador, valor: Any, campo: str) -> Alojamiento | None:
    if valor is None:
        return None
    if isinstance(valor, str):
        limpio = valor.strip()
        return Alojamiento(nombre=limpio) if limpio else None
    if isinstance(valor, dict):
        v.claves_desconocidas(valor, _CLAVES_ALOJAMIENTO, campo)
        nombre = _texto_obligatorio(v, valor, "nombre", f"{campo}.nombre")
        direccion = _texto_opcional(v, valor, "direccion", f"{campo}.direccion")
        notas = _leer_textos(v, valor.get("notas"), f"{campo}.notas")
        if nombre:
            return Alojamiento(nombre=nombre, direccion=direccion, notas=notas)
        return None
    v.error(campo, "Debe ser texto o un objeto con «nombre» y, opcionalmente, «direccion» y «notas».")
    return None


def _parsear_dias(
    v: _Validador,
    datos: dict[str, Any],
    paradas: list[Parada],
    fechas: Fechas | None,
) -> list[Dia]:
    metadatos: dict[int, Dia] = {}
    valor = datos.get("dias")
    dias_explicitos = valor is not None
    if valor is not None:
        if not isinstance(valor, list):
            v.error("dias", "Debe ser una lista de días.")
        else:
            for indice, elemento in enumerate(valor):
                campo = f"dias[{indice}]"
                if not isinstance(elemento, dict):
                    v.error(campo, "Cada día debe ser un objeto.")
                    continue
                v.claves_desconocidas(elemento, _CLAVES_DIA, campo)
                numero_valor = elemento.get("numero")
                if not _es_entero(numero_valor) or numero_valor < 1:
                    v.error(f"{campo}.numero", "Es obligatorio y debe ser un entero mayor o igual que 1.")
                    continue
                numero = int(numero_valor)
                if numero in metadatos:
                    v.error(f"{campo}.numero", f"El día {numero} está repetido.")
                    continue
                titulo = _texto_opcional(v, elemento, "titulo", f"{campo}.titulo")
                fecha = _normalizar_fecha(elemento.get("fecha"), v, f"{campo}.fecha")
                notas = _leer_textos(v, elemento.get("notas"), f"{campo}.notas")
                alojamiento = _parsear_alojamiento(v, elemento.get("alojamiento"), f"{campo}.alojamiento")
                metadatos[numero] = Dia(
                    numero=numero,
                    titulo=titulo,
                    fecha=fecha,
                    notas=notas,
                    alojamiento=alojamiento,
                )

    numeros_paradas = {p.dia for p in paradas}
    if dias_explicitos:
        for numero in sorted(numeros_paradas - set(metadatos)):
            v.aviso(f"El día {numero} no estaba en «dias»; se ha creado automáticamente.")

    numeros = sorted(set(metadatos) | numeros_paradas)
    dias: list[Dia] = []
    for numero in numeros:
        dia = metadatos.get(numero) or Dia(numero=numero)
        if fechas is not None:
            if dia.fecha is None:
                calculada = fechas.inicio + timedelta(days=numero - 1)
                if calculada > fechas.fin:
                    v.error(
                        f"dias[{numero}].fecha",
                        f"La fecha calculada para el día {numero} ({calculada.isoformat()}) "
                        "queda fuera del rango de fechas del viaje.",
                    )
                else:
                    dia.fecha = calculada
            elif not (fechas.inicio <= dia.fecha <= fechas.fin):
                v.error(
                    f"dias[{numero}].fecha",
                    f"La fecha del día {numero} ({dia.fecha.isoformat()}) está fuera del rango del viaje.",
                )
        dias.append(dia)

    if dias and [d.numero for d in dias] != list(range(1, len(dias) + 1)):
        v.aviso(
            "Los números de día no son consecutivos ("
            + ", ".join(str(d.numero) for d in dias)
            + ")."
        )

    for dia in dias:
        if dia.numero not in numeros_paradas and not dia.notas and dia.alojamiento is None:
            v.aviso(f"El día {dia.numero} no tiene paradas ni notas; se mostrará como día libre.")

    return dias


def _parsear_presupuesto(v: _Validador, datos: dict[str, Any]) -> list[Gasto]:
    valor = datos.get("presupuesto")
    if valor is None:
        return []
    if not isinstance(valor, list):
        v.error("presupuesto", "Debe ser una lista de gastos.")
        return []
    gastos: list[Gasto] = []
    for indice, elemento in enumerate(valor):
        campo = f"presupuesto[{indice}]"
        if not isinstance(elemento, dict):
            v.error(campo, "Cada gasto debe ser un objeto.")
            continue
        v.claves_desconocidas(elemento, _CLAVES_GASTO, campo)
        concepto = _texto_obligatorio(v, elemento, "concepto", f"{campo}.concepto")
        importe_valor = elemento.get("importe")
        importe = 0.0
        if not _es_numero(importe_valor):
            v.error(f"{campo}.importe", "Es obligatorio y debe ser un número.")
        else:
            importe = float(importe_valor)
        categoria = _texto_opcional(v, elemento, "categoria", f"{campo}.categoria") or "General"
        nota = _texto_opcional(v, elemento, "nota", f"{campo}.nota")
        por_persona_valor = elemento.get("por_persona", False)
        if not isinstance(por_persona_valor, bool):
            v.error(f"{campo}.por_persona", "Debe ser true o false.")
            por_persona_valor = False
        gastos.append(
            Gasto(
                concepto=concepto or "Gasto",
                importe=importe,
                categoria=categoria,
                nota=nota,
                por_persona=por_persona_valor,
            )
        )
    return gastos


def parsear_viaje(datos: Any) -> tuple[Viaje, list[str]]:
    """Valida un diccionario YAML y devuelve el modelo y la lista de avisos."""
    v = _Validador()
    if not isinstance(datos, dict):
        raise ErrorValidacion([{"campo": None, "mensaje": "El archivo debe contener un objeto YAML en la raíz."}])

    v.claves_desconocidas(datos, _CLAVES_VIAJE, "")

    version = datos.get("version", 1)
    if not _es_entero(version) or version != 1:
        v.error("version", "Versión no soportada. Usa version: 1 (o elimina el campo).")

    titulo = _texto_obligatorio(v, datos, "titulo", "titulo")
    subtitulo = _texto_opcional(v, datos, "subtitulo", "subtitulo")
    descripcion = _texto_opcional(v, datos, "descripcion", "descripcion")
    zona = _texto_opcional(v, datos, "zona", "zona")
    fechas = _parsear_fechas(v, datos)
    perfil = _normalizar_perfil(datos.get("perfil"), v, "perfil")

    viajeros_valor = datos.get("viajeros", 1)
    if not _es_entero(viajeros_valor) or viajeros_valor < 1:
        v.error("viajeros", "Debe ser un número entero mayor o igual que 1.")
        viajeros = 1
    else:
        viajeros = int(viajeros_valor)

    moneda_valor = datos.get("moneda", "EUR")
    if not isinstance(moneda_valor, str) or not _RE_MONEDA.match(moneda_valor.strip()):
        v.error("moneda", "Debe ser un código de tres letras, por ejemplo «EUR».")
        moneda = "EUR"
    else:
        moneda = moneda_valor.strip().upper()

    paradas = _parsear_paradas(v, datos)
    dias = _parsear_dias(v, datos, paradas, fechas)
    presupuesto = _parsear_presupuesto(v, datos)
    notas = _leer_textos(v, datos.get("notas"), "notas")
    checklist = _leer_textos(v, datos.get("checklist"), "checklist")

    if v.errores:
        raise ErrorValidacion(v.errores)

    paradas.sort(key=lambda p: (p.dia, p.orden))
    for indice, parada in enumerate(paradas, start=1):
        parada.indice = indice

    viaje = Viaje(
        titulo=titulo,
        subtitulo=subtitulo,
        descripcion=descripcion,
        zona=zona,
        fechas=fechas,
        perfil=perfil,
        viajeros=viajeros,
        moneda=moneda,
        paradas=paradas,
        dias=dias,
        presupuesto=presupuesto,
        notas=notas,
        checklist=checklist,
    )
    return viaje, v.avisos


def leer_yaml(ruta: Path) -> Any:
    """Lee un YAML mostrando errores claros de archivo o sintaxis."""
    if not ruta.exists():
        raise ErrorValidacion([{"campo": None, "mensaje": f"No existe el archivo «{ruta}»."}])
    if ruta.is_dir():
        raise ErrorValidacion([{"campo": None, "mensaje": f"«{ruta}» es un directorio, no un archivo YAML."}])
    try:
        texto = ruta.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ErrorValidacion(
            [{"campo": None, "mensaje": f"El archivo no está codificado en UTF-8: {exc}"}]
        ) from exc
    try:
        return yaml.safe_load(texto)
    except yaml.YAMLError as exc:
        problema = getattr(exc, "problem", None) or "sintaxis YAML no válida"
        marca = getattr(exc, "problem_mark", None)
        ubicacion = f" (línea {marca.line + 1}, columna {marca.column + 1})" if marca else ""
        raise ErrorValidacion(
            [{"campo": None, "mensaje": f"No se pudo leer el YAML: {problema}{ubicacion}."}]
        ) from exc


def cargar_viaje(ruta: Path) -> tuple[Viaje, list[str]]:
    """Carga y valida un archivo de viaje."""
    datos = leer_yaml(ruta)
    return parsear_viaje(datos)
