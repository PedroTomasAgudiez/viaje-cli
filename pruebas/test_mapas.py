import xml.etree.ElementTree as ET
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from viaje.mapas import (
    COLOR_ACENTO,
    PALETA_DIAS,
    PALETA_GRIS,
    _tesela_para_svg,
    color_dia,
    generar_mapa,
    generar_ruta_svg,
)

from conftest import TILE_PNG, RedSimulada

PARADAS = [
    {"id": "a", "nombre": "Alhambra", "indice": 1, "dia": 1, "lat": 37.176055, "lon": -3.588110},
    {"id": "b", "nombre": "Mirador", "indice": 2, "dia": 1, "lat": 37.181041, "lon": -3.592662},
    {"id": "c", "nombre": "Catedral", "indice": 3, "dia": 2, "lat": 37.176460, "lon": -3.599214},
]

TRAMOS = [
    {
        "dia": 1,
        "estado": "ok",
        "geometria": [[37.176055, -3.588110], [37.1785, -3.5904], [37.181041, -3.592662]],
    },
    {
        "dia": 2,
        "estado": "recto",
        "geometria": [[37.181041, -3.592662], [37.176460, -3.599214]],
    },
]


def _contar_color(ruta: Path, color_hex: str) -> int:
    color = tuple(int(color_hex.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    with Image.open(ruta).convert("RGB") as imagen:
        # Pillow 13 recomienda get_flattened_data(); mantenemos getdata() para versiones antiguas.
        if hasattr(imagen, "get_flattened_data"):
            pixeles = imagen.get_flattened_data()
        else:  # pragma: no cover - Pillow < 12
            pixeles = imagen.getdata()
        return sum(1 for pixel in pixeles if pixel == color)


def test_color_dia():
    assert color_dia(1, [1, 2, 3]) == PALETA_DIAS[0]
    assert color_dia(2, [1, 2, 3]) == PALETA_DIAS[1]
    assert color_dia(1, [1]) == COLOR_ACENTO
    assert color_dia(99, [1, 2]) == COLOR_ACENTO
    assert color_dia(2, [1, 2], por_dia=False) == COLOR_ACENTO
    assert color_dia(2, [1, 2, 3, 4, 5, 6, 7, 8, 9]) == PALETA_DIAS[1]
    # Estilo gris
    assert color_dia(1, [1, 2], estilo="gris") == PALETA_GRIS[0]
    assert color_dia(2, [1, 2], estilo="gris") == PALETA_GRIS[1]
    assert color_dia(1, [1], estilo="gris") == PALETA_GRIS[0]


def test_mapa_png_esquematico_sin_red(tmp_path):
    simulador = RedSimulada(tmp_path)
    salida = tmp_path / "mapa.png"
    meta = generar_mapa(salida, PARADAS, TRAMOS, simulador.servicio(sin_red=True), ancho=900, alto=560)
    assert meta["ok"] is True
    assert meta["formato"] == "png"
    assert meta["modo"] == "esquematico"
    assert meta["ancho"] == 900 and meta["alto"] == 560
    assert salida.is_file()
    with Image.open(salida) as imagen:
        assert imagen.size == (900, 560)
        assert imagen.format == "PNG"
    assert meta["avisos"] and "esquemático" in meta["avisos"][0]
    # Se han dibujado la ruta (incluido el tramo discontinuo) y los marcadores.
    assert _contar_color(salida, COLOR_ACENTO) > 300
    assert simulador.contar("tile") == 0


def test_mapa_png_con_teselas_y_cache(tmp_path):
    simulador = RedSimulada(tmp_path)
    salida = tmp_path / "mapa.png"
    meta = generar_mapa(salida, PARADAS, TRAMOS, simulador.servicio(), ancho=900, alto=560)
    assert meta["modo"] == "teselas"
    assert meta["teselas"] > 0
    assert meta["teselas_descargadas"] == meta["teselas"]
    assert meta["avisos"] == []
    assert simulador.contar("tile") == meta["teselas"]
    assert _contar_color(salida, PALETA_DIAS[0]) > 100
    assert _contar_color(salida, PALETA_DIAS[1]) > 50

    # Segunda generación: todas las teselas salen de la caché, incluso sin red.
    meta2 = generar_mapa(salida, PARADAS, TRAMOS, simulador.servicio(sin_red=True), ancho=900, alto=560)
    assert meta2["modo"] == "teselas"
    assert meta2["teselas_cache"] == meta2["teselas"]
    assert meta2["teselas_descargadas"] == 0
    assert simulador.contar("tile") == meta["teselas"]


def test_mapa_png_cae_a_esquematico_si_fallan_teselas(tmp_path):
    simulador = RedSimulada(tmp_path)
    simulador.fallar_teselas = True
    salida = tmp_path / "mapa.png"
    meta = generar_mapa(salida, PARADAS, TRAMOS, simulador.servicio(), ancho=640, alto=400)
    assert meta["modo"] == "esquematico"
    assert any("No se pudieron obtener" in aviso for aviso in meta["avisos"])
    assert salida.is_file()
    # Se reintenta cada tesela hasta tres veces.
    assert simulador.contar("tile") >= 3


def test_mapa_un_solo_punto_y_marcadores_juntos(tmp_path):
    simulador = RedSimulada(tmp_path)
    paradas = [
        {"id": "a", "nombre": "A", "indice": 1, "dia": 1, "lat": 37.176, "lon": -3.588},
        {"id": "b", "nombre": "B", "indice": 2, "dia": 1, "lat": 37.176, "lon": -3.588},
    ]
    salida = tmp_path / "mapa.png"
    meta = generar_mapa(salida, paradas, [], simulador.servicio(), ancho=640, alto=400)
    assert meta["modo"] == "teselas"
    meta_uno = generar_mapa(
        tmp_path / "uno.png",
        [paradas[0]],
        [],
        simulador.servicio(),
        ancho=640,
        alto=400,
    )
    assert meta_uno["zoom"] >= 14
    assert meta_uno["modo"] == "teselas"


def test_mapa_monocromo(tmp_path):
    simulador = RedSimulada(tmp_path)
    salida_por_dia = tmp_path / "por-dia.png"
    salida_unico = tmp_path / "unico.png"
    generar_mapa(salida_por_dia, PARADAS, TRAMOS, simulador.servicio(), ancho=700, alto=450, por_dia=True)
    generar_mapa(salida_unico, PARADAS, TRAMOS, simulador.servicio(), ancho=700, alto=450, por_dia=False)
    assert _contar_color(salida_por_dia, PALETA_DIAS[1]) > 50
    assert _contar_color(salida_unico, PALETA_DIAS[1]) == 0
    assert _contar_color(salida_unico, COLOR_ACENTO) > 100


def test_mapa_svg_con_teselas_es_xml_valido_y_autocontenido(tmp_path):
    simulador = RedSimulada(tmp_path)
    salida = tmp_path / "mapa.svg"
    meta = generar_mapa(salida, PARADAS, TRAMOS, simulador.servicio(), formato="svg", ancho=900, alto=560)
    assert meta["formato"] == "svg"
    assert meta["modo"] == "teselas"
    contenido = salida.read_text(encoding="utf-8")
    raiz = ET.fromstring(contenido)
    assert raiz.tag == "{http://www.w3.org/2000/svg}svg"
    assert raiz.attrib["width"] == "900" and raiz.attrib["height"] == "560"
    assert raiz.attrib["viewBox"] == "0 0 900 560"
    # Teselas incrustadas como data URI (no hay enlaces externos).
    assert contenido.count('xlink:href="data:image/png;base64,') == meta["teselas"]
    assert "http://tile" not in contenido and "https://tile" not in contenido
    # Ruta continua y tramo recto discontinuo, colores por día, marcadores y atribución.
    assert f'stroke="{PALETA_DIAS[0]}"' in contenido
    assert f'stroke="{PALETA_DIAS[1]}"' in contenido
    assert "stroke-dasharray=" in contenido
    assert ">1</text>" in contenido and ">2</text>" in contenido and ">3</text>" in contenido
    assert "© OpenStreetMap contributors" in contenido
    assert "<title" not in contenido  # los títulos son cosa de la maquetación

    # Reutiliza la caché de teselas sin red.
    meta2 = generar_mapa(
        tmp_path / "mapa2.svg", PARADAS, TRAMOS, simulador.servicio(sin_red=True), formato="svg", ancho=900, alto=560
    )
    assert meta2["modo"] == "teselas"
    assert meta2["teselas_cache"] == meta2["teselas"]
    assert simulador.contar("tile") == meta["teselas"]


def test_mapa_svg_esquematico_sin_red(tmp_path):
    simulador = RedSimulada(tmp_path)
    salida = tmp_path / "mapa.svg"
    meta = generar_mapa(salida, PARADAS, TRAMOS, simulador.servicio(sin_red=True), formato="svg", ancho=700, alto=450)
    assert meta["modo"] == "esquematico"
    contenido = salida.read_text(encoding="utf-8")
    ET.fromstring(contenido)
    assert "Esquemático · © OpenStreetMap contributors" in contenido
    assert 'xlink:href="data:image' not in contenido
    assert "<line" in contenido  # rejilla esquemática
    assert "stroke-dasharray=" in contenido
    assert "© OpenStreetMap contributors" in contenido


def test_mapa_valida_entradas(tmp_path):
    simulador = RedSimulada(tmp_path)
    with pytest.raises(ValueError):
        generar_mapa(tmp_path / "x.png", [], [], simulador.servicio())
    with pytest.raises(ValueError):
        generar_mapa(tmp_path / "x.png", PARADAS, TRAMOS, simulador.servicio(), ancho=100, alto=100)
    with pytest.raises(ValueError):
        generar_mapa(tmp_path / "x.png", PARADAS, TRAMOS, simulador.servicio(), formato="pdf")
    with pytest.raises(ValueError):
        generar_mapa(tmp_path / "x.png", [{"indice": 1, "lat": "x", "lon": 1}], [], simulador.servicio())
    with pytest.raises(ValueError):
        generar_mapa(
            tmp_path / "x.svg",
            PARADAS,
            [{"dia": 1, "estado": "ok", "geometria": [["mal", 1]]}],
            simulador.servicio(),
            formato="svg",
        )
    with pytest.raises(ValueError):
        generar_mapa(tmp_path / "x.png", PARADAS, TRAMOS, simulador.servicio(), capa="rara")
    with pytest.raises(ValueError):
        generar_mapa(tmp_path / "x.png", PARADAS, TRAMOS, simulador.servicio(), etiquetas="iconos")
    with pytest.raises(ValueError):
        generar_mapa(tmp_path / "x.png", PARADAS, TRAMOS, simulador.servicio(), estilo="sepia")


def test_mapa_proyeccion_y_capa_base(tmp_path):
    simulador = RedSimulada(tmp_path)
    meta_completo = generar_mapa(
        tmp_path / "completo.png", PARADAS, TRAMOS, simulador.servicio(), ancho=900, alto=560
    )
    proyeccion = meta_completo["proyeccion"]
    assert proyeccion["zoom"] == meta_completo["zoom"]
    assert proyeccion["escala"] == meta_completo["escala"]
    assert [p["id"] for p in proyeccion["paradas"]] == ["a", "b", "c"]
    assert [p["indice"] for p in proyeccion["paradas"]] == [1, 2, 3]
    for posicion in proyeccion["paradas"]:
        assert 0 <= posicion["x"] <= 900
        assert 0 <= posicion["y"] <= 560
    # Las paradas 1 y 2 están más cerca entre sí que de la 3 (día distinto).
    p1, p2, p3 = ((p["x"], p["y"]) for p in proyeccion["paradas"])
    assert ((p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2) ** 0.5 < 500

    meta_base = generar_mapa(
        tmp_path / "base.png",
        PARADAS,
        TRAMOS,
        simulador.servicio(),
        ancho=900,
        alto=560,
        capa="base",
    )
    assert meta_base["capa"] == "base"
    assert meta_base["etiquetas"] == "ninguna"
    assert meta_base["proyeccion"] == proyeccion
    assert meta_base["modo"] == "teselas"
    # Sin ruta ni marcadores no aparecen los colores de la paleta de días.
    assert _contar_color(tmp_path / "base.png", PALETA_DIAS[0]) == 0
    assert _contar_color(tmp_path / "base.png", PALETA_DIAS[1]) == 0

    svg_base = tmp_path / "base.svg"
    meta_base_svg = generar_mapa(
        svg_base,
        PARADAS,
        TRAMOS,
        simulador.servicio(),
        formato="svg",
        ancho=900,
        alto=560,
        capa="base",
    )
    assert meta_base_svg["proyeccion"] == proyeccion
    contenido = svg_base.read_text(encoding="utf-8")
    ET.fromstring(contenido)
    assert '<g class="ruta"' not in contenido
    assert '<g class="paradas"' not in contenido
    assert "<polyline" not in contenido
    assert 'class="teselas"' in contenido
    assert "© OpenStreetMap contributors" in contenido  # atribución y escala sí van en la capa base


def test_mapa_etiquetas_nombres_y_ninguna(tmp_path):
    simulador = RedSimulada(tmp_path)
    svg_nombres = tmp_path / "nombres.svg"
    generar_mapa(
        svg_nombres,
        PARADAS,
        TRAMOS,
        simulador.servicio(),
        formato="svg",
        ancho=900,
        alto=560,
        etiquetas="nombres",
    )
    contenido = svg_nombres.read_text(encoding="utf-8")
    ET.fromstring(contenido)
    assert '<g class="etiquetas">' in contenido
    assert ">Alhambra</text>" in contenido
    assert ">Mirador</text>" in contenido
    assert ">Catedral</text>" in contenido
    assert ">1</text>" in contenido and ">2</text>" in contenido  # el número sigue en el marcador

    svg_ninguna = tmp_path / "ninguna.svg"
    generar_mapa(
        svg_ninguna,
        PARADAS,
        TRAMOS,
        simulador.servicio(),
        formato="svg",
        ancho=900,
        alto=560,
        etiquetas="ninguna",
    )
    contenido = svg_ninguna.read_text(encoding="utf-8")
    assert '<g class="paradas">' in contenido
    assert '<g class="etiquetas">' not in contenido
    assert ">1</text>" not in contenido and ">2</text>" not in contenido
    assert "Alhambra" not in contenido

    # En PNG también funciona (sin excepción) y el archivo es válido.
    salida_png = tmp_path / "nombres.png"
    generar_mapa(
        salida_png, PARADAS, TRAMOS, simulador.servicio(), ancho=900, alto=560, etiquetas="nombres"
    )
    with Image.open(salida_png) as imagen:
        assert imagen.size == (900, 560)


def test_mapa_estilo_gris(tmp_path):
    simulador = RedSimulada(tmp_path)
    svg = tmp_path / "gris.svg"
    meta = generar_mapa(
        svg,
        PARADAS,
        TRAMOS,
        simulador.servicio(),
        formato="svg",
        ancho=900,
        alto=560,
        estilo="gris",
        etiquetas="nombres",
    )
    assert meta["estilo"] == "gris"
    contenido = svg.read_text(encoding="utf-8")
    ET.fromstring(contenido)
    assert f'stroke="{PALETA_GRIS[0]}"' in contenido
    assert f'stroke="{PALETA_GRIS[1]}"' in contenido
    assert PALETA_DIAS[0] not in contenido and PALETA_DIAS[1] not in contenido

    png = tmp_path / "gris.png"
    generar_mapa(png, PARADAS, TRAMOS, simulador.servicio(), ancho=900, alto=560, estilo="gris")
    assert _contar_color(png, PALETA_GRIS[0]) > 100
    assert _contar_color(png, PALETA_GRIS[1]) > 50
    assert _contar_color(png, PALETA_DIAS[0]) == 0
    assert _contar_color(png, PALETA_DIAS[1]) == 0

    # Las teselas SVG se convierten a escala de grises de verdad.
    gris = _tesela_para_svg(TILE_PNG, "gris")
    with Image.open(BytesIO(gris)).convert("RGB") as imagen:
        for r, g, b in list(imagen.get_flattened_data())[::97]:
            assert r == g == b
    assert _tesela_para_svg(TILE_PNG, "color") == TILE_PNG


def test_ruta_transparente_svg(tmp_path):
    salida = tmp_path / "ruta.svg"
    meta = generar_ruta_svg(salida, PARADAS, TRAMOS, ancho=900, alto=560)
    assert meta["ok"] is True and meta["formato"] == "svg" and meta["tipo"] == "ruta"
    assert meta["capa"] == "solo_ruta"
    assert meta["etiquetas"] == "numeros" and meta["estilo"] == "color"
    assert [p["id"] for p in meta["proyeccion"]["paradas"]] == ["a", "b", "c"]
    assert meta["avisos"] == []
    contenido = salida.read_text(encoding="utf-8")
    raiz = ET.fromstring(contenido)
    assert raiz.tag.endswith("svg")
    assert raiz.attrib["width"] == "900" and raiz.attrib["viewBox"] == "0 0 900 560"
    assert "OpenStreetMap" in raiz.attrib["data-atribucion"]
    assert "OpenStreetMap" in contenido.split("</desc>")[0]
    # No hay fondo, teselas, escala ni norte visibles: solo ruta y paradas.
    for prohibido in ("<image", "<rect", '<g class="teselas"', "Esquemático"):
        assert prohibido not in contenido
    assert 'class="ruta"' in contenido and 'class="paradas"' in contenido
    assert "stroke-dasharray=" in contenido  # tramo recto discontinuo
    assert f'stroke="{PALETA_DIAS[0]}"' in contenido
    assert f'stroke="{PALETA_DIAS[1]}"' in contenido
    assert ">1</text>" in contenido and ">2</text>" in contenido and ">3</text>" in contenido
    assert '<g class="etiquetas">' not in contenido

    # Variante con nombres y estilo gris.
    salida2 = tmp_path / "ruta-gris.svg"
    generar_ruta_svg(
        salida2, PARADAS, TRAMOS, ancho=900, alto=560, etiquetas="nombres", estilo="gris"
    )
    contenido2 = salida2.read_text(encoding="utf-8")
    ET.fromstring(contenido2)
    assert '<g class="etiquetas">' in contenido2
    assert ">Alhambra</text>" in contenido2
    assert f'stroke="{PALETA_GRIS[0]}"' in contenido2
    assert PALETA_DIAS[0] not in contenido2

    with pytest.raises(ValueError):
        generar_ruta_svg(tmp_path / "x.svg", PARADAS, TRAMOS, ancho=100, alto=100)
    with pytest.raises(ValueError):
        generar_ruta_svg(tmp_path / "x.svg", PARADAS, TRAMOS, estilo="sepia")
    with pytest.raises(ValueError):
        generar_ruta_svg(tmp_path / "x.svg", [], TRAMOS)
