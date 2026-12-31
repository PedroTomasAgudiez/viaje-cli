import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PIL import Image

from viaje.activos import (
    AMBITOS,
    construir_datos,
    construir_geojson,
    generar_activos,
)
from viaje.mapas import PALETA_DIAS, PALETA_GRIS
from viaje.modelo import cargar_viaje
from viaje.preparar import preparar_archivo

from conftest import RedSimulada, escribir_viaje, texto_viaje_minimo

LUGARES_4 = (
    "Alhambra, Granada, España",
    "Mirador de San Nicolás, Granada, España",
    "Catedral de Granada, España",
    "Parque de las Ciencias, Granada, España",
)


def preparar(tmp_path, texto=None, *, sim=None):
    simulador = sim or RedSimulada(tmp_path)
    ruta = escribir_viaje(
        tmp_path,
        texto if texto is not None else texto_viaje_minimo(lugares=LUGARES_4, dia_segunda=2),
    )
    estado, _, viaje, _ = preparar_archivo(ruta, simulador.servicio())
    return viaje, estado, simulador, ruta


def test_construir_datos_completo(tmp_path):
    viaje, estado, _sim, _ruta = preparar(tmp_path)
    datos = construir_datos(viaje, estado)

    assert datos["version"] == 1
    assert datos["titulo"] == "Escapada de prueba"
    assert datos["subtitulo"] == "Un fin de semana tranquilo"
    assert datos["estilo"] == "color"
    assert datos["perfil"] == "a_pie" and datos["perfil_etiqueta"] == "A pie"
    assert datos["viajeros"] == 2 and datos["moneda"] == "EUR"
    assert datos["fechas"] == {"inicio": "2027-05-01", "fin": "2027-05-02"}
    assert datos["atribucion"]["mapas"] == "© OpenStreetMap contributors"
    assert "ODbL" in datos["atribucion"]["licencia_datos"]

    assert [d["numero"] for d in datos["dias"]] == [1, 2]
    assert datos["dias"][0]["color"] == PALETA_DIAS[0]
    assert datos["dias"][1]["color"] == PALETA_DIAS[1]
    assert datos["dias"][0]["paradas"] == ["parada-1", "parada-2"]
    assert datos["dias"][1]["paradas"] == ["parada-3", "parada-4"]
    assert datos["dias"][0]["fecha"] == "2027-05-01"
    assert datos["dias"][0]["distancia_m"] == 1200.0
    assert datos["dias"][0]["duracion_s"] == 900.0
    assert datos["dias"][1]["distancia_m"] == 1200.0

    assert [p["indice"] for p in datos["paradas"]] == [1, 2, 3, 4]
    assert [p["color"] for p in datos["paradas"]] == [
        PALETA_DIAS[0],
        PALETA_DIAS[0],
        PALETA_DIAS[1],
        PALETA_DIAS[1],
    ]
    primera = datos["paradas"][0]
    assert primera["id"] == "parada-1" and primera["dia"] == 1
    assert primera["lat"] == pytest.approx(37.176055)
    assert primera["lon"] == pytest.approx(-3.588110)
    assert primera["horario"] == "09:00 – 10:00"
    assert "simulado" in primera["direccion"]
    assert "simulado" in primera["direccion_geocodificada"]
    assert primera["enlaces"]["osm"] == (
        "https://www.openstreetmap.org/?mlat=37.176055&mlon=-3.588110#map=17/37.176055/-3.588110"
    )
    assert primera["enlaces"]["google_maps"] == (
        "https://www.google.com/maps/search/?api=1&query=37.176055%2C-3.588110"
    )

    assert len(datos["tramos"]) == 2
    tramo = datos["tramos"][0]
    assert tramo["desde_indice"] == 1 and tramo["hasta_indice"] == 2
    assert tramo["desde_nombre"] == "Parada 1" and tramo["hasta_nombre"] == "Parada 2"
    assert tramo["estado"] == "ok" and tramo["distancia_m"] == 1200.0
    assert "geometria" not in tramo and tramo["puntos_geometria"] >= 2
    assert "fossgis_osrm_foot" in tramo["enlaces"]["osm"]
    assert "37.176055%2C-3.588110%3B37.181041%2C-3.592662" in tramo["enlaces"]["osm"]
    assert "origin=37.176055%2C-3.588110" in tramo["enlaces"]["google_maps"]
    assert "travelmode=walking" in tramo["enlaces"]["google_maps"]

    assert datos["resumen"]["dias"] == 2
    assert datos["resumen"]["paradas"] == 4
    assert datos["resumen"]["tramos_calculados"] == 2
    assert datos["resumen"]["distancia_total_m"] == 2400.0
    assert datos["resumen"]["duracion_total_s"] == 1800.0
    assert datos["resumen"]["presupuesto_total"] == 55.0
    assert datos["resumen"]["presupuesto_por_persona"] == 27.5

    assert datos["colores"]["acento"] == PALETA_DIAS[0]
    assert datos["colores"]["por_dia"] == {"1": PALETA_DIAS[0], "2": PALETA_DIAS[1]}

    presupuesto = datos["presupuesto"]
    assert presupuesto["total"] == 55.0 and presupuesto["por_persona"] == 27.5
    assert presupuesto["por_categoria"] == {"Entradas": 20.0, "Comida": 35.0}
    assert presupuesto["gastos"][0]["importe"] == 10.0
    assert presupuesto["gastos"][0]["importe_total"] == 20.0
    assert presupuesto["gastos"][0]["por_persona"] is True

    assert datos["notas"] == ["Llevar calzado cómodo."]
    assert datos["checklist"] == ["DNI", "Cargador"]


def test_construir_datos_sin_presupuesto_ni_fechas(tmp_path):
    texto = """
titulo: "Minimalista"
paradas:
  - { id: unico, nombre: "Único", lat: 37.176, lon: -3.588 }
"""
    viaje, estado, _sim, _ruta = preparar(tmp_path, texto)
    datos = construir_datos(viaje, estado)
    assert datos["fechas"] is None
    assert datos["presupuesto"]["gastos"] == []
    assert datos["presupuesto"]["total"] == 0.0
    assert datos["presupuesto"]["por_persona"] == 0.0
    assert datos["resumen"]["presupuesto_total"] == 0.0
    assert datos["tramos"] == []
    assert datos["colores"]["por_dia"] == {"1": PALETA_DIAS[0]}


def test_construir_geojson(tmp_path):
    viaje, estado, _sim, _ruta = preparar(tmp_path)
    geojson = construir_geojson(viaje, estado)
    assert geojson["type"] == "FeatureCollection"
    assert geojson["name"] == "Escapada de prueba"
    assert geojson["atribucion"] == "© OpenStreetMap contributors"
    features = geojson["features"]
    assert len(features) == 6
    puntos = [f for f in features if f["properties"]["tipo"] == "parada"]
    lineas = [f for f in features if f["properties"]["tipo"] == "tramo"]
    assert len(puntos) == 4 and len(lineas) == 2
    assert puntos[0]["geometry"] == {"type": "Point", "coordinates": [-3.588110, 37.176055]}
    assert puntos[0]["properties"]["indice"] == 1
    assert puntos[0]["properties"]["nombre"] == "Parada 1"
    assert puntos[0]["properties"]["color"] == PALETA_DIAS[0]
    assert "openstreetmap.org" in puntos[0]["properties"]["enlaces"]["osm"]
    assert "google.com/maps" in puntos[0]["properties"]["enlaces"]["google_maps"]
    assert lineas[0]["geometry"]["type"] == "LineString"
    assert len(lineas[0]["geometry"]["coordinates"]) >= 2
    assert lineas[0]["geometry"]["coordinates"][0] == [-3.588110, 37.176055]
    assert lineas[0]["properties"]["dia"] == 1
    assert lineas[0]["properties"]["desde"] == "parada-1"
    assert lineas[0]["properties"]["hasta"] == "parada-2"
    assert lineas[0]["properties"]["color"] == PALETA_DIAS[0]
    assert "fossgis_osrm_foot" in lineas[0]["properties"]["enlaces"]["osm"]
    assert lineas[1]["properties"]["color"] == PALETA_DIAS[1]


def test_estilo_gris_y_enlaces_por_perfil(tmp_path):
    texto = texto_viaje_minimo(perfil="bici")
    viaje, estado, _sim, _ruta = preparar(tmp_path, texto)
    datos = construir_datos(viaje, estado, estilo="gris")
    assert datos["estilo"] == "gris"
    assert datos["colores"]["paleta"] == list(PALETA_GRIS)
    assert datos["colores"]["acento"] == PALETA_GRIS[0]
    assert datos["colores"]["tinta"] == "#111111"
    assert datos["colores"]["por_dia"] == {"1": PALETA_GRIS[0]}
    assert {p["color"] for p in datos["paradas"]} == {PALETA_GRIS[0]}
    assert {d["color"] for d in datos["dias"]} == {PALETA_GRIS[0]}
    assert "fossgis_osrm_bike" in datos["tramos"][0]["enlaces"]["osm"]
    assert "travelmode=bicycling" in datos["tramos"][0]["enlaces"]["google_maps"]
    geojson = construir_geojson(viaje, estado, estilo="gris")
    assert geojson["estilo"] == "gris"
    assert geojson["features"][0]["properties"]["color"] == PALETA_GRIS[0]
    with pytest.raises(ValueError):
        construir_datos(viaje, estado, estilo="sepia")


def test_geojson_tramo_de_distancia_cero_es_linea_valida(tmp_path):
    texto = """
titulo: "Mismo sitio"
paradas:
  - { id: a, nombre: "A", lat: 37.176, lon: -3.588 }
  - { id: b, nombre: "B", lat: 37.176, lon: -3.588 }
"""
    viaje, estado, _sim, _ruta = preparar(tmp_path, texto)
    lineas = [f for f in construir_geojson(viaje, estado)["features"] if f["properties"]["tipo"] == "tramo"]
    assert len(lineas) == 1
    coords = lineas[0]["geometry"]["coordinates"]
    assert len(coords) == 2 and coords[0] == coords[1]
    assert lineas[0]["properties"]["estado"] == "ok"


def test_generar_activos_kit_completo(tmp_path):
    viaje, estado, simulador, _ruta = preparar(tmp_path)
    salida = tmp_path / "kit"
    resultado = generar_activos(
        viaje,
        estado,
        simulador.servicio(),
        salida,
        ambitos=("viaje", "dias", "paradas"),
        formatos=("png", "svg"),
        ancho=800,
        alto=500,
    )
    assert resultado["ok"] is True
    assert Path(resultado["salida_dir"]) == salida.resolve()
    assert Path(resultado["manifiesto"]) == salida / "assets.json"
    assert Path(resultado["datos"]) == salida / "datos.json"
    assert Path(resultado["geojson"]) == salida / "ruta.geojson"

    # 1 viaje + 2 días + 4 paradas = 7 mapas por formato, 14 en total.
    assert len(resultado["mapas"]) == 14
    assert {m["formato"] for m in resultado["mapas"]} == {"png", "svg"}
    assert {m["modo"] for m in resultado["mapas"]} == {"teselas"}
    assert resultado["avisos"] == []
    for entrada in resultado["mapas"]:
        ruta_mapa = salida / entrada["archivo"]
        assert ruta_mapa.is_file(), entrada["archivo"]
        assert entrada["ancho"] == 800 and entrada["alto"] == 500
        assert entrada["ambito"].startswith(("viaje", "dia:", "parada:"))
        assert entrada["avisos"] == []
        if entrada["formato"] == "png":
            with Image.open(ruta_mapa) as imagen:
                assert imagen.size == (800, 500)
        else:
            raiz = ET.fromstring(ruta_mapa.read_text(encoding="utf-8"))
            assert raiz.tag.endswith("svg")
    nombres = {entrada["archivo"] for entrada in resultado["mapas"]}
    assert {
        "mapas/mapa-viaje.png",
        "mapas/mapa-viaje.svg",
        "mapas/mapa-dia-1.png",
        "mapas/mapa-dia-2.svg",
        "mapas/mapa-parada-parada-1.png",
        "mapas/mapa-parada-parada-4.svg",
    } <= nombres

    manifiesto = json.loads((salida / "assets.json").read_text(encoding="utf-8"))
    assert manifiesto["version"] == 1
    assert manifiesto["titulo"] == "Escapada de prueba"
    assert manifiesto["datos"] == "datos.json" and manifiesto["geojson"] == "ruta.geojson"
    assert len(manifiesto["mapas"]) == 14
    assert manifiesto["colores"]["por_dia"] == {"1": PALETA_DIAS[0], "2": PALETA_DIAS[1]}
    assert manifiesto["avisos"] == []
    assert not any(Path(e["archivo"]).is_absolute() for e in manifiesto["mapas"])

    datos = json.loads((salida / "datos.json").read_text(encoding="utf-8"))
    assert datos["titulo"] == "Escapada de prueba"
    assert len(datos["paradas"]) == 4
    geojson = json.loads((salida / "ruta.geojson").read_text(encoding="utf-8"))
    assert geojson["type"] == "FeatureCollection" and len(geojson["features"]) == 6

    # El mapa de un día usa numeración global y el color de su día.
    svg_dia2 = (salida / "mapas" / "mapa-dia-2.svg").read_text(encoding="utf-8")
    assert ">3</text>" in svg_dia2 and ">4</text>" in svg_dia2
    assert f'stroke="{PALETA_DIAS[1]}"' in svg_dia2
    assert f'stroke="{PALETA_DIAS[0]}"' not in svg_dia2
    # El mapa de una parada lleva su número global.
    svg_parada4 = (salida / "mapas" / "mapa-parada-parada-4.svg").read_text(encoding="utf-8")
    assert ">4</text>" in svg_parada4 and f'fill="{PALETA_DIAS[1]}"' in svg_parada4

    # Una segunda generación sin red reutiliza las teselas de la caché.
    peticiones_antes = len(simulador.peticiones)
    resultado2 = generar_activos(
        viaje,
        estado,
        simulador.servicio(sin_red=True),
        salida,
        ambitos=("viaje",),
        formatos=("png",),
        ancho=800,
        alto=500,
    )
    assert resultado2["avisos"] == []
    assert {m["modo"] for m in resultado2["mapas"]} == {"teselas"}
    assert len(simulador.peticiones) == peticiones_antes


def test_generar_activos_solo_datos(tmp_path):
    viaje, estado, simulador, _ruta = preparar(tmp_path)
    salida = tmp_path / "solo-datos"
    resultado = generar_activos(
        viaje,
        estado,
        simulador.servicio(),
        salida,
        ambitos=(),
        formatos=("png",),
    )
    assert resultado["mapas"] == []
    assert (salida / "datos.json").is_file()
    assert (salida / "ruta.geojson").is_file()
    manifiesto = json.loads((salida / "assets.json").read_text(encoding="utf-8"))
    assert manifiesto["mapas"] == []
    assert not (salida / "mapas").exists()
    assert simulador.contar("tile") == 0


def test_generar_activos_dia_sin_paradas(tmp_path):
    texto = """
titulo: "Con día libre"
zona: "Granada, España"
perfil: a_pie
paradas:
  - { id: a, nombre: "A", consulta: "Alhambra, Granada, España", dia: 1 }
  - { id: b, nombre: "B", consulta: "Catedral de Granada, España", dia: 1 }
dias:
  - { numero: 1, titulo: "Día uno" }
  - { numero: 2, titulo: "Día libre", notas: "Descanso." }
"""
    viaje, estado, simulador, _ruta = preparar(tmp_path, texto)
    salida = tmp_path / "kit"
    resultado = generar_activos(
        viaje,
        estado,
        simulador.servicio(),
        salida,
        ambitos=("viaje", "dias"),
        formatos=("png",),
        ancho=640,
        alto=400,
    )
    assert {m["archivo"] for m in resultado["mapas"]} == {"mapas/mapa-viaje.png", "mapas/mapa-dia-1.png"}
    assert any("día 2 no tiene paradas" in aviso for aviso in resultado["avisos"])
    manifiesto = json.loads((salida / "assets.json").read_text(encoding="utf-8"))
    assert manifiesto["avisos"] == resultado["avisos"]


def test_generar_activos_sin_red_esquematico(tmp_path):
    viaje, estado, simulador, _ruta = preparar(tmp_path)
    salida = tmp_path / "kit"
    resultado = generar_activos(
        viaje,
        estado,
        simulador.servicio(sin_red=True),
        salida,
        ambitos=("viaje", "dias"),
        formatos=("png", "svg"),
        ancho=640,
        alto=400,
    )
    assert {m["modo"] for m in resultado["mapas"]} == {"esquematico"}
    assert resultado["avisos"] and any("esquemático" in a for a in resultado["avisos"])
    for entrada in resultado["mapas"]:
        assert (salida / entrada["archivo"]).is_file()
        assert entrada["avisos"]
    assert simulador.contar("tile") == 0


def test_generar_activos_extras_rutas_y_capas(tmp_path):
    viaje, estado, simulador, _ruta = preparar(tmp_path)
    salida = tmp_path / "kit"
    resultado = generar_activos(
        viaje,
        estado,
        simulador.servicio(),
        salida,
        ambitos=("viaje", "dias"),
        formatos=("png", "svg"),
        extras=("rutas", "capas"),
        etiquetas="nombres",
        estilo="gris",
        ancho=640,
        alto=400,
    )
    assert resultado["extras"] == ["rutas", "capas"]
    assert resultado["estilo"] == "gris" and resultado["etiquetas"] == "nombres"
    assert resultado["eliminados"] == [] and resultado["avisos"] == []
    # (1 viaje + 2 días) × 2 formatos × 2 capas (completa y base) = 12 mapas
    assert len(resultado["mapas"]) == 12
    completos = [m for m in resultado["mapas"] if m["capa"] == "completa"]
    bases = [m for m in resultado["mapas"] if m["capa"] == "base"]
    assert len(completos) == 6 and len(bases) == 6
    for entrada in resultado["mapas"]:
        ruta_archivo = salida / entrada["archivo"]
        assert ruta_archivo.is_file()
        assert len(entrada["proyeccion"]["paradas"]) == len(entrada["paradas"])
        assert entrada["proyeccion"]["zoom"] == entrada["zoom"]
        for pos in entrada["proyeccion"]["paradas"]:
            assert 0 <= pos["x"] <= 640 and 0 <= pos["y"] <= 400
    assert {m["archivo"] for m in bases} == {
        "mapas/mapa-viaje-base.png",
        "mapas/mapa-viaje-base.svg",
        "mapas/mapa-dia-1-base.png",
        "mapas/mapa-dia-1-base.svg",
        "mapas/mapa-dia-2-base.png",
        "mapas/mapa-dia-2-base.svg",
    }
    assert all(m["tramos"] == 0 for m in bases)
    assert all(m["tramos"] >= 1 for m in completos)

    svg_completo = (salida / "mapas" / "mapa-viaje.svg").read_text(encoding="utf-8")
    ET.fromstring(svg_completo)
    assert '<g class="etiquetas">' in svg_completo
    assert ">Parada 1</text>" in svg_completo
    assert f'stroke="{PALETA_GRIS[0]}"' in svg_completo
    assert ">Parada 1</text>" not in (salida / "mapas" / "mapa-viaje-base.svg").read_text(encoding="utf-8")
    svg_base = (salida / "mapas" / "mapa-viaje-base.svg").read_text(encoding="utf-8")
    ET.fromstring(svg_base)
    assert "<polyline" not in svg_base and '<g class="paradas"' not in svg_base

    # Rutas transparentes
    assert [r["archivo"] for r in resultado["rutas"]] == [
        "rutas/ruta-viaje.svg",
        "rutas/ruta-dia-1.svg",
        "rutas/ruta-dia-2.svg",
    ]
    for entrada in resultado["rutas"]:
        ruta_svg = salida / entrada["archivo"]
        contenido = ruta_svg.read_text(encoding="utf-8")
        raiz = ET.fromstring(contenido)
        assert raiz.attrib["width"] == "640" and raiz.attrib["height"] == "400"
        # Sin teselas ni fondo; los <rect> que aparecen son solo las cajas de las etiquetas.
        assert "<image" not in contenido and '<rect width="640" height="400"' not in contenido
        assert '<g class="etiquetas">' in contenido
        assert f'stroke="{PALETA_GRIS[1]}"' in contenido or f'stroke="{PALETA_GRIS[0]}"' in contenido
        assert entrada["proyeccion"]["paradas"]

    manifiesto = json.loads((salida / "assets.json").read_text(encoding="utf-8"))
    assert manifiesto["extras"] == ["rutas", "capas"]
    assert manifiesto["estilo"] == "gris" and manifiesto["etiquetas"] == "nombres"
    assert len(manifiesto["mapas"]) == 12 and len(manifiesto["rutas"]) == 3
    assert manifiesto["colores"]["paleta"] == list(PALETA_GRIS)
    datos = json.loads((salida / "datos.json").read_text(encoding="utf-8"))
    assert datos["estilo"] == "gris"
    assert datos["colores"]["por_dia"] == {"1": PALETA_GRIS[0], "2": PALETA_GRIS[1]}
    assert ">Parada 2</text>" in (salida / "rutas" / "ruta-dia-1.svg").read_text(encoding="utf-8")


def test_extras_rutas_sin_mapas_y_capas_sin_mapas(tmp_path):
    viaje, estado, simulador, _ruta = preparar(tmp_path)
    salida = tmp_path / "solo-rutas"
    resultado = generar_activos(
        viaje,
        estado,
        simulador.servicio(),
        salida,
        ambitos=(),
        formatos=("png",),
        extras=("rutas",),
        ancho=640,
        alto=400,
    )
    assert resultado["mapas"] == []
    assert [r["archivo"] for r in resultado["rutas"]] == [
        "rutas/ruta-viaje.svg",
        "rutas/ruta-dia-1.svg",
        "rutas/ruta-dia-2.svg",
    ]
    assert not (salida / "mapas").exists() and (salida / "rutas").is_dir()
    assert simulador.contar("tile") == 0
    manifiesto = json.loads((salida / "assets.json").read_text(encoding="utf-8"))
    assert manifiesto["extras"] == ["rutas"] and len(manifiesto["rutas"]) == 3

    salida2 = tmp_path / "capas-sin-mapas"
    resultado2 = generar_activos(
        viaje,
        estado,
        simulador.servicio(),
        salida2,
        ambitos=(),
        formatos=("png",),
        extras=("capas",),
    )
    assert resultado2["mapas"] == [] and resultado2["rutas"] == []
    assert any("No se generaron capas base" in aviso for aviso in resultado2["avisos"])
    assert not (salida2 / "mapas").exists()


def test_limpiar_assets_obsoletos(tmp_path):
    viaje, estado, simulador, _ruta = preparar(tmp_path)
    salida = tmp_path / "kit"
    generar_activos(
        viaje,
        estado,
        simulador.servicio(),
        salida,
        ambitos=("viaje", "dias", "paradas"),
        formatos=("png", "svg"),
        extras=("rutas", "capas"),
        ancho=640,
        alto=400,
    )
    assert (salida / "mapas" / "mapa-dia-1.png").is_file()
    assert (salida / "rutas" / "ruta-viaje.svg").is_file()
    ajeno = salida / "notas-personales.txt"
    ajeno.write_text("no tocar", encoding="utf-8")

    # Sin --limpiar, los archivos antiguos permanecen aunque no estén en el manifiesto nuevo.
    resultado_sin = generar_activos(
        viaje,
        estado,
        simulador.servicio(sin_red=True),
        salida,
        ambitos=("viaje",),
        formatos=("png",),
        ancho=640,
        alto=400,
    )
    assert resultado_sin["eliminados"] == []
    assert (salida / "mapas" / "mapa-dia-1.png").is_file()
    manifiesto = json.loads((salida / "assets.json").read_text(encoding="utf-8"))
    assert [m["archivo"] for m in manifiesto["mapas"]] == ["mapas/mapa-viaje.png"]

    # Volvemos a generar el kit grande para probar la limpieza desde un manifiesto completo.
    generar_activos(
        viaje,
        estado,
        simulador.servicio(sin_red=True),
        salida,
        ambitos=("viaje", "dias", "paradas"),
        formatos=("png", "svg"),
        extras=("rutas", "capas"),
        ancho=640,
        alto=400,
    )
    resultado = generar_activos(
        viaje,
        estado,
        simulador.servicio(sin_red=True),
        salida,
        ambitos=("viaje",),
        formatos=("png",),
        extras=(),
        ancho=640,
        alto=400,
        limpiar=True,
    )
    assert "mapas/mapa-dia-1.png" in resultado["eliminados"]
    assert "mapas/mapa-viaje-base.svg" in resultado["eliminados"]
    assert "rutas/ruta-viaje.svg" in resultado["eliminados"]
    # 7 ámbitos (viaje + 2 días + 4 paradas) × 2 formatos × 2 capas = 28 mapas,
    # más 3 rutas y 2 archivos de datos: 33 archivos; se conservan 3.
    assert len(resultado["eliminados"]) == 30
    assert resultado["avisos"] == []
    assert sorted(p.name for p in (salida / "mapas").iterdir()) == ["mapa-viaje.png"]
    assert not (salida / "rutas").exists()
    assert ajeno.read_text(encoding="utf-8") == "no tocar"
    assert (salida / "datos.json").is_file() and (salida / "ruta.geojson").is_file()
    manifiesto = json.loads((salida / "assets.json").read_text(encoding="utf-8"))
    assert [m["archivo"] for m in manifiesto["mapas"]] == ["mapas/mapa-viaje.png"]
    assert manifiesto["rutas"] == [] and manifiesto["extras"] == []

    # Un manifiesto manipulado con rutas fuera de la carpeta no debe borrar archivos ajenos.
    fuera = tmp_path / "fuera.txt"
    fuera.write_text("importante", encoding="utf-8")
    manifiesto["datos"] = "notas-personales.txt"
    manifiesto["geojson"] = "../fuera.txt"
    manifiesto["mapas"].append({"archivo": "../fuera.txt"})
    manifiesto["mapas"].append({"archivo": "mapas/../../fuera.txt"})
    manifiesto["mapas"].append({"archivo": "notas-personales.txt"})
    manifiesto["mapas"].append({"archivo": "mapas/../notas-personales.txt"})
    (salida / "assets.json").write_text(json.dumps(manifiesto), encoding="utf-8")
    resultado2 = generar_activos(
        viaje,
        estado,
        simulador.servicio(sin_red=True),
        salida,
        ambitos=("viaje",),
        formatos=("png",),
        ancho=640,
        alto=400,
        limpiar=True,
    )
    assert fuera.read_text(encoding="utf-8") == "importante"
    assert ajeno.is_file() and resultado2["eliminados"] == []

    # Un manifiesto corrupto no rompe la generación: avisa y no limpia.
    (salida / "assets.json").write_text("{corrupto", encoding="utf-8")
    resultado3 = generar_activos(
        viaje,
        estado,
        simulador.servicio(sin_red=True),
        salida,
        ambitos=("viaje",),
        formatos=("png",),
        ancho=640,
        alto=400,
        limpiar=True,
    )
    assert any("No se pudo leer el manifiesto anterior" in aviso for aviso in resultado3["avisos"])
    assert ajeno.is_file()


def test_generar_activos_validaciones(tmp_path):
    viaje, estado, simulador, _ruta = preparar(tmp_path)
    with pytest.raises(ValueError):
        generar_activos(viaje, estado, simulador.servicio(), tmp_path / "k", ambitos=("planeta",))
    with pytest.raises(ValueError):
        generar_activos(viaje, estado, simulador.servicio(), tmp_path / "k", formatos=("pdf",))
    with pytest.raises(ValueError):
        generar_activos(viaje, estado, simulador.servicio(), tmp_path / "k", formatos=())
    with pytest.raises(ValueError):
        generar_activos(viaje, estado, simulador.servicio(), tmp_path / "k", extras=("otro",))
    with pytest.raises(ValueError):
        generar_activos(viaje, estado, simulador.servicio(), tmp_path / "k", etiquetas="iconos")
    with pytest.raises(ValueError):
        generar_activos(viaje, estado, simulador.servicio(), tmp_path / "k", estilo="sepia")
    with pytest.raises(ValueError):
        generar_activos(viaje, estado, simulador.servicio(), tmp_path / "k", ancho=100, alto=100)
    archivo = tmp_path / "soy-un-archivo"
    archivo.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        generar_activos(viaje, estado, simulador.servicio(), archivo)
    assert AMBITOS == ("viaje", "dias", "paradas")
