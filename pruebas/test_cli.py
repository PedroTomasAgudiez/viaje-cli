import json
from pathlib import Path

import pytest
import yaml

from viaje.cli import main
from viaje.modelo import cargar_viaje, parsear_viaje
from viaje.preparar import leer_estado, ruta_estado

from conftest import RedSimulada, escribir_viaje, texto_viaje_minimo


def salida_json(capsys) -> dict:
    capturado = capsys.readouterr()
    return json.loads(capturado.out)


def _conectar_simulador(monkeypatch, simulador):
    monkeypatch.setattr("viaje.cli.ServicioRed", lambda sin_red=False: simulador.servicio(sin_red=sin_red))


def test_cli_sin_argumentos_y_version(capsys):
    assert main([]) == 0
    texto = capsys.readouterr().out
    assert "Generador de assets para planes de viaje" in texto
    assert "viaje assets" in texto
    with pytest.raises(SystemExit) as info:
        main(["--version"])
    assert info.value.code == 0
    assert "viaje-cli 0.3.0" in capsys.readouterr().out


def test_cli_nuevo_validar_esquema_y_ejemplo(tmp_path, capsys):
    carpeta = tmp_path / "mi-viaje"
    codigo = main(
        [
            "nuevo",
            str(carpeta),
            "--titulo",
            'Ruta "especial" en 2 días',
            "--perfil",
            "bici",
            "--json",
        ]
    )
    assert codigo == 0
    datos = salida_json(capsys)
    assert datos["ok"] is True
    archivo = carpeta / "viaje.yaml"
    assert archivo.is_file()
    viaje, _ = cargar_viaje(archivo)
    assert viaje.titulo == 'Ruta "especial" en 2 días'
    assert viaje.perfil == "bici"
    assert len(viaje.paradas) == 5

    # Sin --forzar no se sobrescribe.
    assert main(["nuevo", str(carpeta), "--json"]) == 2
    assert salida_json(capsys)["ok"] is False
    assert (
        main(
            [
                "nuevo",
                str(carpeta),
                "--forzar",
                "--titulo",
                'Ruta "especial" en 2 días',
                "--perfil",
                "bici",
            ]
        )
        == 0
    )
    texto = capsys.readouterr().out
    assert "Plantilla creada" in texto and "viaje assets" in texto

    assert main(["validar", str(archivo)]) == 0
    texto = capsys.readouterr().out
    assert "Válido" in texto and "perfil Bicicleta" in texto
    assert "Secciones" not in texto

    assert main(["validar", str(archivo), "--json"]) == 0
    datos = salida_json(capsys)
    assert datos["ok"] is True and datos["paradas"] == 5 and datos["errores"] == []
    assert "secciones_pdf" not in datos

    assert main(["esquema"]) == 0
    esquema = json.loads(capsys.readouterr().out)
    assert esquema["$schema"].startswith("https://json-schema.org/")
    assert "paradas" in esquema["properties"]
    assert "pdf" not in esquema["properties"]

    assert main(["ejemplo"]) == 0
    ejemplo = yaml.safe_load(capsys.readouterr().out)
    viaje_ejemplo, _ = parsear_viaje(ejemplo)
    assert viaje_ejemplo.perfil == "a_pie"
    assert viaje_ejemplo.titulo == "Granada en 2 días"
    assert "pdf" not in ejemplo


def test_cli_validar_errores_json_y_humano(tmp_path, capsys):
    ruta = tmp_path / "mal.yaml"
    ruta.write_text('titulo: "Sin paradas"\nparadas: []\ncolor: rojo\npdf: {}\n', encoding="utf-8")
    assert main(["validar", str(ruta), "--json"]) == 2
    datos = salida_json(capsys)
    assert datos["ok"] is False
    campos = {e["campo"] for e in datos["errores"]}
    assert {"paradas", "color", "pdf"} <= campos

    assert main(["validar", str(ruta)]) == 2
    capturado = capsys.readouterr()
    assert "Error:" in capturado.err
    assert "paradas" in capturado.err
    assert capturado.out == ""

    assert main(["validar", str(tmp_path / "no-existe.yaml"), "--json"]) == 2
    datos = salida_json(capsys)
    assert "No existe el archivo" in datos["errores"][0]["mensaje"]


def test_cli_preparar_sin_red_sin_cache(tmp_path, entorno_cache, capsys):
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo())
    assert main(["preparar", str(ruta), "--sin-red", "--json"]) == 3
    datos = salida_json(capsys)
    assert datos["ok"] is False
    assert len(datos["errores"]) == 3
    assert all("sin conexión" in e["mensaje"] for e in datos["errores"])

    assert main(["preparar", str(ruta), "--sin-red"]) == 3
    capturado = capsys.readouterr()
    assert "Error:" in capturado.err and "paradas[id=parada-1]" in capturado.err


def test_cli_preparar_y_mapa_png_svg_flujo(tmp_path, monkeypatch, capsys):
    simulador = RedSimulada(tmp_path)
    _conectar_simulador(monkeypatch, simulador)
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo())

    assert main(["preparar", str(ruta), "--json"]) == 0
    datos = salida_json(capsys)
    assert datos["ok"] is True
    assert datos["reutilizado"] is False
    assert datos["perfil"] == "a_pie"
    assert datos["resumen"]["paradas"] == 3
    assert datos["resumen"]["tramos"] == 2
    assert len(datos["tramos"]) == 2
    assert all("geometria" not in t and t["puntos_geometria"] >= 2 for t in datos["tramos"])
    assert ruta_estado(ruta).is_file()
    assert leer_estado(ruta)["resumen"]["tramos_calculados"] == 2

    assert main(["preparar", str(ruta)]) == 0
    texto = capsys.readouterr().out
    assert "reutilizado" in texto and "Distancia total" in texto

    mapa_viaje = tmp_path / "mapa-viaje.png"
    assert (
        main(["mapa", str(ruta), "--salida", str(mapa_viaje), "--ancho", "900", "--alto", "560", "--json"])
        == 0
    )
    datos = salida_json(capsys)
    assert datos["ok"] is True and datos["formato"] == "png"
    assert datos["modo"] == "teselas" and datos["ambito"] == "viaje"
    assert mapa_viaje.is_file()

    # El formato se deduce de la extensión .svg; el mapa de día conserva la numeración global.
    mapa_dia = tmp_path / "dia-1.svg"
    assert main(["mapa", str(ruta), "--ambito", "dia:1", "--salida", str(mapa_dia), "--ancho", "800", "--alto", "500"]) == 0
    texto = capsys.readouterr().out
    assert "Mapa SVG generado" in texto
    contenido = mapa_dia.read_text(encoding="utf-8")
    assert contenido.startswith("<svg")
    assert ">2</text>" in contenido and ">3</text>" in contenido  # las tres paradas son del día 1

    # Sin --salida usa un nombre por defecto junto al YAML.
    assert (
        main(
            [
                "mapa",
                str(ruta),
                "--ambito",
                "parada:parada-2",
                "--formato",
                "svg",
                "--ancho",
                "640",
                "--alto",
                "400",
                "--json",
            ]
        )
        == 0
    )
    datos = salida_json(capsys)
    assert datos["salida"].endswith("mapa-parada-2.svg")
    assert datos["formato"] == "svg"
    assert (ruta.parent / "mapa-parada-2.svg").is_file()

    assert main(["mapa", str(ruta), "--ambito", "dia:9", "--json"]) == 2
    assert salida_json(capsys)["ok"] is False
    assert main(["mapa", str(ruta), "--ambito", "planeta", "--json"]) == 2
    assert salida_json(capsys)["ok"] is False
    assert main(["mapa", str(ruta), "--salida", str(tmp_path / "x.svg"), "--formato", "png", "--json"]) == 2
    assert salida_json(capsys)["ok"] is False
    assert main(["mapa", str(ruta), "--salida", str(tmp_path / "x.webp"), "--json"]) == 2
    assert salida_json(capsys)["ok"] is False


def test_cli_assets_flujo_json_y_humano(tmp_path, monkeypatch, capsys):
    simulador = RedSimulada(tmp_path)
    _conectar_simulador(monkeypatch, simulador)
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo())
    kit = tmp_path / "kit"

    assert (
        main(
            [
                "assets",
                str(ruta),
                "--salida-dir",
                str(kit),
                "--mapas",
                "viaje,dias",
                "--formatos",
                "png,svg",
                "--ancho",
                "800",
                "--alto",
                "500",
                "--json",
            ]
        )
        == 0
    )
    datos = salida_json(capsys)
    assert datos["ok"] is True
    assert Path(datos["salida_dir"]) == kit.resolve()
    assert Path(datos["manifiesto"]).is_file()
    assert Path(datos["datos"]).is_file()
    assert Path(datos["geojson"]).is_file()
    assert len(datos["mapas"]) == 4  # viaje + un día, en PNG y SVG
    assert {m["formato"] for m in datos["mapas"]} == {"png", "svg"}
    assert {m["modo"] for m in datos["mapas"]} == {"teselas"}
    assert datos["avisos"] == []
    for entrada in datos["mapas"]:
        assert (kit / entrada["archivo"]).is_file()
    manifiesto = json.loads((kit / "assets.json").read_text(encoding="utf-8"))
    assert manifiesto["titulo"] == "Escapada de prueba"
    datos_json = json.loads((kit / "datos.json").read_text(encoding="utf-8"))
    assert datos_json["resumen"]["paradas"] == 3
    assert datos_json["colores"]["por_dia"] == {"1": "#D9480F"}
    geojson = json.loads((kit / "ruta.geojson").read_text(encoding="utf-8"))
    assert geojson["type"] == "FeatureCollection" and len(geojson["features"]) == 5

    # Salida humana
    kit2 = tmp_path / "kit2"
    assert main(["assets", str(ruta), "--salida-dir", str(kit2), "--mapas", "viaje", "--ancho", "640", "--alto", "400"]) == 0
    texto = capsys.readouterr().out
    assert "Assets generados en" in texto and "Manifiesto:" in texto
    assert "Mapas: 1" in texto and "mapa-viaje.png" in texto

    # Solo datos (sin mapas)
    kit3 = tmp_path / "kit3"
    assert main(["assets", str(ruta), "--salida-dir", str(kit3), "--mapas", "ninguno", "--json"]) == 0
    datos = salida_json(capsys)
    assert datos["mapas"] == [] and (kit3 / "datos.json").is_file()
    assert not (kit3 / "mapas").exists()

    # Todas las paradas
    kit4 = tmp_path / "kit4"
    assert (
        main(
            [
                "assets",
                str(ruta),
                "--salida-dir",
                str(kit4),
                "--mapas",
                "paradas",
                "--ancho",
                "640",
                "--alto",
                "400",
                "--json",
            ]
        )
        == 0
    )
    datos = salida_json(capsys)
    assert {m["archivo"] for m in datos["mapas"]} == {
        "mapas/mapa-parada-parada-1.png",
        "mapas/mapa-parada-parada-2.png",
        "mapas/mapa-parada-parada-3.png",
    }


def test_cli_assets_argumentos_invalidos(tmp_path, monkeypatch, capsys):
    simulador = RedSimulada(tmp_path)
    _conectar_simulador(monkeypatch, simulador)
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo())
    assert main(["assets", str(ruta), "--mapas", "planeta", "--json"]) == 2
    assert salida_json(capsys)["ok"] is False
    assert main(["assets", str(ruta), "--formatos", "pdf", "--json"]) == 2
    assert salida_json(capsys)["ok"] is False
    assert main(["assets", str(ruta), "--ancho", "100", "--json"]) == 2
    assert salida_json(capsys)["ok"] is False
    assert main(["assets", str(ruta), "--mapas", "ninguno,viaje", "--json"]) == 2
    assert salida_json(capsys)["ok"] is False
    salida_archivo = tmp_path / "soy-archivo"
    salida_archivo.write_text("x", encoding="utf-8")
    assert main(["assets", str(ruta), "--salida-dir", str(salida_archivo), "--json"]) == 2
    assert salida_json(capsys)["ok"] is False
    # Los errores de opciones se detectan antes de preparar el viaje o pedir red.
    assert simulador.peticiones == []


def test_cli_assets_sin_red_sin_estado_ni_cache(tmp_path, entorno_cache, capsys):
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo())
    assert main(["assets", str(ruta), "--sin-red", "--json"]) == 3
    datos = salida_json(capsys)
    assert datos["ok"] is False and datos["errores"]


def test_cli_mapa_capa_base_etiquetas_y_estilo(tmp_path, monkeypatch, capsys):
    simulador = RedSimulada(tmp_path)
    _conectar_simulador(monkeypatch, simulador)
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo())
    salida = tmp_path / "mapa-base.svg"
    assert (
        main(
            [
                "mapa",
                str(ruta),
                "--salida",
                str(salida),
                "--capa",
                "base",
                "--etiquetas",
                "nombres",
                "--estilo",
                "gris",
                "--ancho",
                "800",
                "--alto",
                "500",
                "--json",
            ]
        )
        == 0
    )
    datos = salida_json(capsys)
    assert datos["ok"] is True
    assert datos["capa"] == "base" and datos["estilo"] == "gris"
    assert datos["etiquetas"] == "ninguna"  # una capa base no dibuja marcadores
    assert [p["id"] for p in datos["proyeccion"]["paradas"]] == ["parada-1", "parada-2", "parada-3"]
    contenido = salida.read_text(encoding="utf-8")
    assert "<polyline" not in contenido and '<g class="paradas"' not in contenido
    assert "#111827" in contenido  # tinta del estilo gris en escala/norte
    assert "#D9480F" not in contenido  # sin colores de la paleta a color

    # Mapa completo con etiquetas de nombre y estilo gris
    salida2 = tmp_path / "mapa-nombres.png"
    assert (
        main(
            [
                "mapa",
                str(ruta),
                "--salida",
                str(salida2),
                "--etiquetas",
                "nombres",
                "--estilo",
                "gris",
                "--ancho",
                "800",
                "--alto",
                "500",
                "--json",
            ]
        )
        == 0
    )
    datos = salida_json(capsys)
    assert datos["capa"] == "completa" and datos["etiquetas"] == "nombres" and datos["estilo"] == "gris"
    assert salida2.is_file()


def test_cli_assets_extras_limpiar_y_errores(tmp_path, monkeypatch, capsys):
    simulador = RedSimulada(tmp_path)
    _conectar_simulador(monkeypatch, simulador)
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo())
    kit = tmp_path / "kit"

    assert (
        main(
            [
                "assets",
                str(ruta),
                "--salida-dir",
                str(kit),
                "--mapas",
                "viaje,dias",
                "--formatos",
                "png,svg",
                "--extras",
                "todos",
                "--etiquetas",
                "nombres",
                "--estilo",
                "gris",
                "--ancho",
                "640",
                "--alto",
                "400",
                "--json",
            ]
        )
        == 0
    )
    datos = salida_json(capsys)
    assert datos["extras"] == ["rutas", "capas"]
    assert datos["estilo"] == "gris" and datos["etiquetas"] == "nombres"
    # (viaje + 1 día) × 2 formatos × 2 capas = 8 mapas; 2 rutas transparentes
    assert len(datos["mapas"]) == 8 and len(datos["rutas"]) == 2
    assert {m["capa"] for m in datos["mapas"]} == {"completa", "base"}
    assert all(m["proyeccion"]["paradas"] for m in datos["mapas"])
    assert (kit / "rutas" / "ruta-viaje.svg").is_file()
    assert (kit / "mapas" / "mapa-viaje-base.svg").is_file()
    datos_json = json.loads((kit / "datos.json").read_text(encoding="utf-8"))
    assert datos_json["estilo"] == "gris"
    assert "openstreetmap.org" in datos_json["paradas"][0]["enlaces"]["osm"]
    assert "travelmode=walking" in datos_json["tramos"][0]["enlaces"]["google_maps"]

    # Salida humana con extras y sin mapas
    kit2 = tmp_path / "kit2"
    assert (
        main(
            [
                "assets",
                str(ruta),
                "--salida-dir",
                str(kit2),
                "--mapas",
                "ninguno",
                "--extras",
                "rutas",
                "--ancho",
                "640",
                "--alto",
                "400",
            ]
        )
        == 0
    )
    texto = capsys.readouterr().out
    assert "Rutas transparentes: 2" in texto and "Mapas: 0" in texto
    assert (kit2 / "rutas" / "ruta-dia-1.svg").is_file()

    # Limpieza de assets obsoletos
    antes = sorted(p.relative_to(kit).as_posix() for p in kit.rglob("*") if p.is_file())
    assert "rutas/ruta-viaje.svg" in antes and "mapas/mapa-dia-1.png" in antes
    assert (
        main(
            [
                "assets",
                str(ruta),
                "--salida-dir",
                str(kit),
                "--mapas",
                "viaje",
                "--formatos",
                "png",
                "--extras",
                "ninguno",
                "--ancho",
                "640",
                "--alto",
                "400",
                "--limpiar",
            ]
        )
        == 0
    )
    texto = capsys.readouterr().out
    assert "Assets obsoletos eliminados:" in texto
    assert not (kit / "rutas").exists()
    assert sorted(p.name for p in (kit / "mapas").iterdir()) == ["mapa-viaje.png"]

    # Errores de --extras antes de preparar el viaje
    assert main(["assets", str(ruta), "--extras", "planeta", "--json"]) == 2
    assert salida_json(capsys)["ok"] is False
    assert main(["assets", str(ruta), "--extras", "ninguno,capas", "--json"]) == 2
    assert salida_json(capsys)["ok"] is False
    assert main(["assets", str(ruta), "--mapas", "ninguno", "--formatos", "pdf", "--json"]) == 2
    assert salida_json(capsys)["ok"] is False
