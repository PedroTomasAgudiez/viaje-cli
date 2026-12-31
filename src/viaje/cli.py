"""Interfaz de línea de comandos de viaje-cli."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .activos import (
    ALTO_POR_DEFECTO,
    AMBITOS,
    ANCHO_POR_DEFECTO,
    EXTRAS,
    FORMATOS,
    generar_activos,
)
from .errores import ErrorUso, ViajeError
from .formato import formato_distancia, formato_duracion
from .mapas import CAPAS_MAPA, ESTILOS_MAPA, ETIQUETAS_MAPA, FORMATOS_MAPA, generar_mapa
from .modelo import (
    ETIQUETAS_PERFIL,
    PERFILES,
    Viaje,
    cargar_viaje,
)
from .preparar import (
    preparar_archivo,
    ruta_estado,
    vista_publica_estado,
)
from .red import ServicioRed

_DATOS = Path(__file__).resolve().parent / "datos"


# ------------------------------------------------------------------ utilidades CLI
def _configurar_salida() -> None:
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError, OSError):
            pass


def _imprimir_json(datos: Any) -> None:
    print(json.dumps(datos, ensure_ascii=False, indent=2))


def _avisos_texto(avisos: list[str]) -> str:
    if not avisos:
        return ""
    return "Avisos:\n" + "\n".join(f"  - {aviso}" for aviso in avisos) + "\n"


def _leer_recurso(nombre: str) -> str:
    ruta = _DATOS / nombre
    try:
        return ruta.read_text(encoding="utf-8")
    except OSError as exc:
        raise ViajeError(f"No se encontró el recurso interno «{nombre}» en «{ruta}»: {exc}") from exc


def _plantilla_con(titulo: str, perfil: str) -> str:
    texto = _leer_recurso("plantilla.yaml")
    titulo_limpio = " ".join(titulo.split())
    titulo_yaml = titulo_limpio.replace("\\", "\\\\").replace('"', '\\"')
    return texto.replace("__PERFIL__", perfil).replace("__TITULO__", titulo_yaml)


def _resumen_humano(estado: dict[str, Any]) -> str:
    resumen = estado.get("resumen", {})
    lineas = [
        f"Paradas: {resumen.get('paradas', 0)} · Tramos: {resumen.get('tramos', 0)} "
        f"({resumen.get('tramos_calculados', 0)} calculados, {resumen.get('tramos_sin_ruta', 0)} sin ruta)",
        f"Distancia total: {formato_distancia(resumen.get('distancia_total_m'))} · "
        f"Duración estimada: {formato_duracion(resumen.get('duracion_total_s'))}",
    ]
    return "\n".join(lineas)


def _separar_lista(valor: str | None, nombre: str) -> list[str]:
    if valor is None:
        return []
    partes = [p.strip().lower() for p in valor.replace(";", ",").split(",") if p.strip()]
    if not partes:
        raise ErrorUso(f"--{nombre} necesita al menos un valor.")
    return partes


def _parsear_ambitos_assets(valor: str) -> list[str]:
    partes = _separar_lista(valor, "mapas")
    if any(p in ("ninguno", "ninguna", "solo-datos", "datos") for p in partes):
        if len(partes) > 1:
            raise ErrorUso("«ninguno» no se puede combinar con otros valores en --mapas.")
        return []
    ambitos: list[str] = []
    for parte in partes:
        if parte in ("todo", "todos"):
            for ambito in AMBITOS:
                if ambito not in ambitos:
                    ambitos.append(ambito)
        elif parte in AMBITOS:
            if parte not in ambitos:
                ambitos.append(parte)
        else:
            raise ErrorUso(
                f"Ámbito «{parte}» no reconocido en --mapas. Usa viaje, dias, paradas, todos o ninguno."
            )
    return ambitos


def _parsear_formatos_assets(valor: str) -> list[str]:
    partes = _separar_lista(valor, "formatos")
    formatos: list[str] = []
    for parte in partes:
        if parte in ("ambos", "todos"):
            candidatos = list(FORMATOS)
        elif parte in FORMATOS:
            candidatos = [parte]
        else:
            raise ErrorUso(f"Formato «{parte}» no reconocido en --formatos. Usa png, svg o ambos.")
        for formato in candidatos:
            if formato not in formatos:
                formatos.append(formato)
    return formatos


def _parsear_extras_assets(valor: str) -> list[str]:
    partes = _separar_lista(valor, "extras")
    if any(p in ("ninguno", "ninguna") for p in partes):
        if len(partes) > 1:
            raise ErrorUso("«ninguno» no se puede combinar con otros valores en --extras.")
        return []
    extras: list[str] = []
    for parte in partes:
        if parte in ("todo", "todos"):
            candidatos = list(EXTRAS)
        elif parte in EXTRAS:
            candidatos = [parte]
        else:
            raise ErrorUso(
                f"Extra «{parte}» no reconocido en --extras. Usa rutas, capas, todos o ninguno."
            )
        for extra in candidatos:
            if extra not in extras:
                extras.append(extra)
    return extras


# ------------------------------------------------------------------ comandos
def cmd_nuevo(args: argparse.Namespace) -> int:
    carpeta = Path(args.carpeta).expanduser()
    if carpeta.exists() and not carpeta.is_dir():
        raise ErrorUso(f"«{carpeta}» existe y no es un directorio.")
    titulo = args.titulo if args.titulo is not None else "Mi viaje de ejemplo"
    if not " ".join(titulo.split()):
        raise ErrorUso("El título no puede estar vacío.")
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / "viaje.yaml"
    if destino.exists() and not args.forzar:
        raise ErrorUso(f"Ya existe «{destino}». Usa --forzar si quieres sobrescribirlo.")
    contenido = _plantilla_con(titulo, args.perfil)
    try:
        destino.write_text(contenido, encoding="utf-8", newline="\n")
    except OSError as exc:
        raise ErrorUso(f"No se pudo escribir «{destino}»: {exc}") from exc

    if args.json:
        _imprimir_json(
            {
                "ok": True,
                "archivo": str(destino.resolve()),
                "carpeta": str(carpeta.resolve()),
                "titulo": " ".join(titulo.split()),
                "perfil": args.perfil,
            }
        )
    else:
        print(f"Plantilla creada: {destino.resolve()}")
        print("Incluye paradas de ejemplo en Granada; edítala con las de tu viaje.")
        print("Siguientes pasos:")
        print(f'  viaje preparar "{destino}"')
        print(f'  viaje assets "{destino}" --salida-dir "{carpeta.resolve() / "assets"}"')
    return 0


def cmd_validar(args: argparse.Namespace) -> int:
    ruta = Path(args.archivo).expanduser()
    viaje, avisos = cargar_viaje(ruta)
    if args.json:
        _imprimir_json(
            {
                "ok": True,
                "archivo": str(ruta.resolve()),
                "titulo": viaje.titulo,
                "perfil": viaje.perfil,
                "dias": len(viaje.dias),
                "paradas": len(viaje.paradas),
                "avisos": avisos,
                "errores": [],
            }
        )
    else:
        print(
            f"Válido: «{viaje.titulo}» · {len(viaje.dias)} día(s) · "
            f"{len(viaje.paradas)} parada(s) · perfil {ETIQUETAS_PERFIL[viaje.perfil]}"
        )
        texto_avisos = _avisos_texto(avisos)
        if texto_avisos:
            print(texto_avisos.rstrip())
    return 0


def cmd_preparar(args: argparse.Namespace) -> int:
    ruta = Path(args.archivo).expanduser()
    with ServicioRed(sin_red=args.sin_red) as servicio:
        estado, reutilizado, viaje, avisos = preparar_archivo(ruta, servicio, forzar=args.forzar)
    if args.json:
        vista = vista_publica_estado(estado)
        _imprimir_json(
            {
                "ok": True,
                "archivo": str(ruta.resolve()),
                "estado": str(ruta_estado(ruta)),
                "reutilizado": reutilizado,
                "titulo": viaje.titulo,
                "perfil": viaje.perfil,
                **vista,
                "errores": [],
            }
        )
    else:
        modo = "reutilizado (el YAML no ha cambiado)" if reutilizado else "actualizado"
        print(f"Viaje preparado: «{viaje.titulo}» · perfil {ETIQUETAS_PERFIL[viaje.perfil]}")
        print(f"Estado: {ruta_estado(ruta)} ({modo})")
        print(_resumen_humano(estado))
        texto_avisos = _avisos_texto(avisos)
        if texto_avisos:
            print(texto_avisos.rstrip())
        elif not reutilizado:
            print("Sin avisos.")
    return 0


def _ambito_mapa(ambito: str) -> tuple[str, Any]:
    texto = (ambito or "viaje").strip()
    if texto.lower() == "viaje":
        return "viaje", None
    if ":" not in texto:
        raise ErrorUso("Ámbito no válido. Usa «viaje», «dia:N» o «parada:ID».")
    tipo, valor = texto.split(":", 1)
    tipo = tipo.strip().lower()
    valor = valor.strip()
    if tipo == "dia":
        try:
            numero = int(valor)
        except ValueError as exc:
            raise ErrorUso(f"Día «{valor}» no válido en --ambito. Usa, por ejemplo, dia:1.") from exc
        if numero < 1:
            raise ErrorUso("El número de día en --ambito debe ser mayor o igual que 1.")
        return "dia", numero
    if tipo == "parada":
        if not valor:
            raise ErrorUso("Debes indicar el id de la parada en --ambito parada:ID.")
        return "parada", valor
    raise ErrorUso("Ámbito no válido. Usa «viaje», «dia:N» o «parada:ID».")


def cmd_mapa(args: argparse.Namespace) -> int:
    ruta = Path(args.archivo).expanduser().resolve()
    tipo_ambito, valor_ambito = _ambito_mapa(args.ambito)
    ancho = args.ancho if args.ancho is not None else ANCHO_POR_DEFECTO
    alto = args.alto if args.alto is not None else ALTO_POR_DEFECTO
    if ancho < 320:
        raise ErrorUso("--ancho debe ser al menos 320 píxeles.")
    if alto < 240:
        raise ErrorUso("--alto debe ser al menos 240 píxeles.")

    # Formato y ruta de salida
    if args.salida:
        salida = Path(args.salida).expanduser()
        if salida.exists() and salida.is_dir():
            raise ErrorUso(f"La salida «{salida}» es un directorio; indica un archivo .png o .svg.")
        sufijo = salida.suffix.lower()
        if args.formato:
            formato = args.formato
            if sufijo and sufijo != f".{formato}":
                raise ErrorUso(f"La extensión de --salida («{sufijo}») no coincide con --formato {formato}.")
        elif sufijo == ".svg":
            formato = "svg"
        elif sufijo == ".png":
            formato = "png"
        else:
            raise ErrorUso("La salida debe terminar en .png o .svg, o indica --formato png|svg.")
        if not sufijo:
            salida = salida.with_suffix(f".{formato}")
    else:
        formato = args.formato or "png"
        if tipo_ambito == "viaje":
            nombre = "mapa"
        elif tipo_ambito == "dia":
            nombre = f"mapa-dia-{valor_ambito}"
        else:
            nombre = f"mapa-{valor_ambito}"
        if args.capa == "base":
            nombre += "-base"
        salida = ruta.parent / f"{nombre}.{formato}"
    salida = salida.resolve()

    with ServicioRed(sin_red=args.sin_red) as servicio:
        estado, _reutilizado, viaje, _avisos = preparar_archivo(ruta, servicio, forzar=False)

    if tipo_ambito == "dia" and viaje.dia_por_numero(int(valor_ambito)) is None:
        disponibles = ", ".join(str(d.numero) for d in viaje.dias)
        raise ErrorUso(f"El día {valor_ambito} no existe en el viaje. Días disponibles: {disponibles}.")
    if tipo_ambito == "parada" and viaje.parada_por_id(str(valor_ambito)) is None:
        disponibles = ", ".join(p.id for p in viaje.paradas)
        raise ErrorUso(f"No existe la parada «{valor_ambito}». Ids disponibles: {disponibles}.")

    dias_viaje = [d.numero for d in viaje.dias]
    paradas_objetivo: list = []
    if tipo_ambito == "viaje":
        paradas_objetivo = list(viaje.paradas)
        tramos_objetivo = [dict(t) for t in estado.get("tramos", [])]
    elif tipo_ambito == "dia":
        paradas_objetivo = viaje.paradas_de_dia(int(valor_ambito))
        ids_objetivo = {p.id for p in paradas_objetivo}
        tramos_objetivo = [
            dict(t)
            for t in estado.get("tramos", [])
            if t.get("dia") == int(valor_ambito) and t.get("desde") in ids_objetivo and t.get("hasta") in ids_objetivo
        ]
    else:
        parada = viaje.parada_por_id(str(valor_ambito))
        assert parada is not None
        paradas_objetivo = [parada]
        tramos_objetivo = []

    if not paradas_objetivo:
        raise ErrorUso("El ámbito seleccionado no tiene paradas con coordenadas para dibujar.")

    paradas_mapa: list[dict[str, Any]] = []
    for parada in paradas_objetivo:
        datos = estado.get("paradas", {}).get(parada.id)
        if not datos:
            raise ErrorUso(f"El estado no contiene la parada «{parada.id}»; vuelve a ejecutar «viaje preparar».")
        paradas_mapa.append(
            {
                "id": parada.id,
                "nombre": parada.nombre,
                "indice": parada.indice,
                "dia": parada.dia,
                "lat": datos["lat"],
                "lon": datos["lon"],
            }
        )

    with ServicioRed(sin_red=args.sin_red) as servicio:
        metadatos = generar_mapa(
            salida,
            paradas_mapa,
            tramos_objetivo,
            servicio,
            formato=formato,
            ancho=ancho,
            alto=alto,
            por_dia=True,
            dias_color=dias_viaje,
            capa=args.capa,
            etiquetas=args.etiquetas,
            estilo=args.estilo,
        )
    if args.json:
        _imprimir_json({"archivo": str(ruta), "ambito": args.ambito, **metadatos})
    else:
        print(f"Mapa {formato.upper()} generado: {metadatos['salida']}")
        modo = "teselas de OpenStreetMap" if metadatos["modo"] == "teselas" else "esquemático (sin teselas)"
        print(
            f"Modo: {modo} · {metadatos['ancho']}×{metadatos['alto']} px · zoom {metadatos['zoom']} · "
            f"capa {metadatos['capa']} · estilo {metadatos['estilo']}"
        )
        texto_avisos = _avisos_texto(metadatos.get("avisos", []))
        if texto_avisos:
            print(texto_avisos.rstrip())
    return 0


def cmd_assets(args: argparse.Namespace) -> int:
    ruta = Path(args.archivo).expanduser().resolve()
    ambitos = _parsear_ambitos_assets(args.mapas)
    formatos = _parsear_formatos_assets(args.formatos)
    extras = _parsear_extras_assets(args.extras)
    ancho = args.ancho if args.ancho is not None else ANCHO_POR_DEFECTO
    alto = args.alto if args.alto is not None else ALTO_POR_DEFECTO
    if ancho < 320:
        raise ErrorUso("--ancho debe ser al menos 320 píxeles.")
    if alto < 240:
        raise ErrorUso("--alto debe ser al menos 240 píxeles.")
    salida_dir = Path(args.salida_dir).expanduser() if args.salida_dir else ruta.parent / "assets"
    if salida_dir.exists() and not salida_dir.is_dir():
        raise ErrorUso(f"«{salida_dir}» existe y no es un directorio.")

    with ServicioRed(sin_red=args.sin_red) as servicio:
        estado, _reutilizado, viaje, _avisos = preparar_archivo(ruta, servicio, forzar=False)
        try:
            resultado = generar_activos(
                viaje,
                estado,
                servicio,
                salida_dir,
                ambitos=ambitos,
                formatos=formatos,
                extras=extras,
                etiquetas=args.etiquetas,
                estilo=args.estilo,
                ancho=ancho,
                alto=alto,
                limpiar=args.limpiar,
            )
        except ValueError as exc:
            raise ErrorUso(str(exc)) from exc

    if args.json:
        _imprimir_json({"archivo": str(ruta), **resultado, "errores": []})
    else:
        print(f"Assets generados en: {resultado['salida_dir']}")
        print(f"Manifiesto: {resultado['manifiesto']}")
        print(f"Datos: {resultado['datos']} · GeoJSON: {resultado['geojson']}")
        print(f"Estilo: {resultado['estilo']} · Etiquetas: {resultado['etiquetas']} · Extras: {', '.join(resultado['extras']) or 'ninguno'}")
        print(f"Mapas: {len(resultado['mapas'])}")
        for mapa in resultado["mapas"]:
            modo = "teselas" if mapa["modo"] == "teselas" else "esquemático"
            print(f"  - {mapa['archivo']} ({mapa['formato'].upper()}, {mapa['ambito']}, capa {mapa['capa']}, {modo})")
        if resultado["rutas"]:
            print(f"Rutas transparentes: {len(resultado['rutas'])}")
            for ruta_svg in resultado["rutas"]:
                print(f"  - {ruta_svg['archivo']} (SVG, {ruta_svg['ambito']})")
        if resultado.get("eliminados"):
            print("Assets obsoletos eliminados: " + ", ".join(resultado["eliminados"]))
        texto_avisos = _avisos_texto(resultado.get("avisos", []))
        if texto_avisos:
            print(texto_avisos.rstrip())
    return 0


def cmd_esquema(_args: argparse.Namespace) -> int:
    print(_leer_recurso("esquema-viaje.json").rstrip())
    return 0


def cmd_ejemplo(_args: argparse.Namespace) -> int:
    print(_plantilla_con("Granada en 2 días", "a_pie").rstrip())
    return 0


# ------------------------------------------------------------------ parser
def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="viaje",
        description=(
            "Generador de assets para planes de viaje: valida un viaje YAML, localiza sus "
            "paradas, calcula rutas con OpenStreetMap y produce mapas PNG/SVG, datos JSON, "
            "GeoJSON y un manifiesto. La maquetación del PDF no forma parte de la herramienta."
        ),
        epilog=(
            "Ejemplos:\n"
            '  viaje nuevo viajes/granada --titulo "Granada en 2 días" --perfil a_pie\n'
            "  viaje preparar viajes/granada/viaje.yaml --json\n"
            "  viaje assets viajes/granada/viaje.yaml --salida-dir assets/granada\n"
            "  viaje assets viajes/granada/viaje.yaml --mapas viaje,dias --formatos png,svg --extras rutas,capas\n"
            "  viaje assets viajes/granada/viaje.yaml --etiquetas nombres --estilo gris --limpiar\n"
            "  viaje mapa viajes/granada/viaje.yaml --ambito dia:1 --salida mapa-dia1.svg\n"
            "  viaje esquema\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"viaje-cli {__version__}")
    sub = parser.add_subparsers(dest="comando", metavar="COMANDO")

    def agregar_json(p: argparse.ArgumentParser) -> None:
        p.add_argument("--json", action="store_true", help="Muestra la salida en JSON (máquina/IA).")

    # nuevo
    p_nuevo = sub.add_parser("nuevo", help="Crea una carpeta con una plantilla de datos de viaje.")
    p_nuevo.add_argument("carpeta", help="Carpeta donde crear viaje.yaml.")
    p_nuevo.add_argument("--titulo", default=None, help='Título del viaje (por defecto, "Mi viaje de ejemplo").')
    p_nuevo.add_argument("--perfil", choices=PERFILES, default="a_pie", help="Modo de transporte (por defecto: a_pie).")
    p_nuevo.add_argument("--forzar", action="store_true", help="Sobrescribe viaje.yaml si ya existe.")
    agregar_json(p_nuevo)
    p_nuevo.set_defaults(func=cmd_nuevo)

    # validar
    p_validar = sub.add_parser("validar", help="Valida el esquema y la coherencia del YAML.")
    p_validar.add_argument("archivo", help="Ruta al archivo viaje.yaml.")
    agregar_json(p_validar)
    p_validar.set_defaults(func=cmd_validar)

    # preparar
    p_preparar = sub.add_parser("preparar", help="Geocodifica paradas y calcula rutas; guarda el estado.")
    p_preparar.add_argument("archivo", help="Ruta al archivo viaje.yaml.")
    p_preparar.add_argument("--forzar", action="store_true", help="Ignora el estado guardado y recalcula todo.")
    p_preparar.add_argument("--sin-red", action="store_true", help="No hace peticiones externas; usa solo la caché.")
    agregar_json(p_preparar)
    p_preparar.set_defaults(func=cmd_preparar)

    # mapa
    p_mapa = sub.add_parser("mapa", help="Genera un mapa PNG o SVG del viaje, de un día o de una parada.")
    p_mapa.add_argument("archivo", help="Ruta al archivo viaje.yaml.")
    p_mapa.add_argument("--salida", default=None, help="Archivo .png o .svg de salida.")
    p_mapa.add_argument("--ambito", default="viaje", help="viaje (por defecto), dia:N o parada:ID. Mantiene la numeración global de paradas.")
    p_mapa.add_argument("--formato", choices=FORMATOS_MAPA, default=None, help="png o svg. Si se omite, se deduce de --salida o se usa png.")
    p_mapa.add_argument("--capa", choices=CAPAS_MAPA, default="completa", help="completa (por defecto) o base (sin ruta ni marcadores).")
    p_mapa.add_argument("--etiquetas", choices=ETIQUETAS_MAPA, default="numeros", help="numeros (por defecto), nombres (número + nombre) o ninguna.")
    p_mapa.add_argument("--estilo", choices=ESTILOS_MAPA, default="color", help="color (por defecto) o gris.")
    p_mapa.add_argument("--ancho", type=int, default=None, help=f"Ancho en píxeles (por defecto {ANCHO_POR_DEFECTO}).")
    p_mapa.add_argument("--alto", type=int, default=None, help=f"Alto en píxeles (por defecto {ALTO_POR_DEFECTO}).")
    p_mapa.add_argument("--sin-red", action="store_true", help="No hace peticiones externas; usa solo la caché.")
    agregar_json(p_mapa)
    p_mapa.set_defaults(func=cmd_mapa)

    # assets
    p_assets = sub.add_parser(
        "assets",
        help="Genera el kit de assets: mapas, datos.json, ruta.geojson y assets.json.",
    )
    p_assets.add_argument("archivo", help="Ruta al archivo viaje.yaml.")
    p_assets.add_argument("--salida-dir", default=None, help="Carpeta de salida (por defecto: <carpeta-del-yaml>/assets).")
    p_assets.add_argument(
        "--mapas",
        default="viaje,dias",
        metavar="LISTA",
        help="Mapas a generar separados por comas: viaje, dias, paradas, todos o ninguno (por defecto: viaje,dias).",
    )
    p_assets.add_argument(
        "--formatos",
        default="png",
        metavar="LISTA",
        help="Formatos de mapa separados por comas: png, svg o ambos (por defecto: png).",
    )
    p_assets.add_argument(
        "--extras",
        default="ninguno",
        metavar="LISTA",
        help="Extras separados por comas: rutas (SVG transparentes), capas (mapa base por mapa), todos o ninguno (por defecto: ninguno).",
    )
    p_assets.add_argument("--etiquetas", choices=ETIQUETAS_MAPA, default="numeros", help="Etiquetas de los marcadores: numeros (por defecto), nombres (número + nombre) o ninguna.")
    p_assets.add_argument("--estilo", choices=ESTILOS_MAPA, default="color", help="Estilo de mapas y datos: color (por defecto) o gris.")
    p_assets.add_argument("--limpiar", action="store_true", help="Elimina los assets del manifiesto anterior que ya no pertenezcan al kit nuevo.")
    p_assets.add_argument("--ancho", type=int, default=None, help=f"Ancho de los mapas en píxeles (por defecto {ANCHO_POR_DEFECTO}).")
    p_assets.add_argument("--alto", type=int, default=None, help=f"Alto de los mapas en píxeles (por defecto {ALTO_POR_DEFECTO}).")
    p_assets.add_argument("--sin-red", action="store_true", help="No hace peticiones externas; usa solo la caché.")
    agregar_json(p_assets)
    p_assets.set_defaults(func=cmd_assets)

    # esquema y ejemplo
    p_esquema = sub.add_parser("esquema", help="Muestra el JSON Schema del archivo de viaje.")
    p_esquema.set_defaults(func=cmd_esquema)

    p_ejemplo = sub.add_parser("ejemplo", help="Muestra un viaje YAML de ejemplo.")
    p_ejemplo.set_defaults(func=cmd_ejemplo)

    return parser


def main(argv: list[str] | None = None) -> int:
    _configurar_salida()
    parser = construir_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "comando", None):
        parser.print_help()
        return 0

    usar_json = bool(getattr(args, "json", False))
    try:
        return int(args.func(args))
    except ViajeError as exc:
        if usar_json:
            _imprimir_json(
                {
                    "ok": False,
                    "mensaje": exc.mensaje,
                    "errores": exc.errores,
                    "avisos": exc.avisos,
                }
            )
        else:
            print(f"Error: {exc.mensaje}", file=sys.stderr)
            for detalle in exc.errores:
                campo = detalle.get("campo")
                mensaje = detalle.get("mensaje") or ""
                if len(exc.errores) == 1 and mensaje == exc.mensaje:
                    continue
                if campo:
                    print(f"  - {campo}: {mensaje}", file=sys.stderr)
                else:
                    print(f"  - {mensaje}", file=sys.stderr)
            texto_avisos = _avisos_texto(exc.avisos)
            if texto_avisos:
                print(texto_avisos.rstrip(), file=sys.stderr)
        return exc.codigo
    except KeyboardInterrupt:
        if usar_json:
            _imprimir_json({"ok": False, "mensaje": "Operación cancelada por el usuario.", "errores": [], "avisos": []})
        else:
            print("Operación cancelada.", file=sys.stderr)
        return 130
    except Exception as exc:  # pragma: no cover - salvaguarda general
        if os.environ.get("VIAJE_DEBUG"):
            raise
        mensaje = f"Error inesperado: {exc}"
        if usar_json:
            _imprimir_json(
                {
                    "ok": False,
                    "mensaje": mensaje,
                    "errores": [{"campo": None, "mensaje": str(exc)}],
                    "avisos": [],
                }
            )
        else:
            print(mensaje, file=sys.stderr)
            print("Vuelve a ejecutar con VIAJE_DEBUG=1 para ver la traza completa.", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
