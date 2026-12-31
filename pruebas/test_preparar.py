import json
from pathlib import Path

import pytest

from viaje.errores import ErrorServicio, ErrorValidacion
from viaje.preparar import (
    leer_estado,
    preparar_archivo,
    preparar_viaje,
    ruta_estado,
    vista_publica_estado,
)
from viaje.modelo import cargar_viaje

from conftest import RedSimulada, escribir_viaje, texto_viaje_minimo


LUGARES_4 = (
    "Alhambra, Granada, España",
    "Mirador de San Nicolás, Granada, España",
    "Catedral de Granada, España",
    "Parque de las Ciencias, Granada, España",
)


def test_preparar_archivo_geocodifica_rutea_y_reutiliza(tmp_path):
    simulador = RedSimulada(tmp_path)
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo(lugares=LUGARES_4, dia_segunda=2))
    servicio = simulador.servicio()

    estado, reutilizado, viaje, avisos = preparar_archivo(ruta, servicio)
    assert reutilizado is False
    assert viaje.titulo == "Escapada de prueba"
    assert ruta_estado(ruta).is_file()
    assert leer_estado(ruta) == estado
    assert simulador.contar("nominatim") == 4
    assert simulador.contar("/route/v1/") == 2
    assert len(estado["tramos"]) == 2
    assert [t["dia"] for t in estado["tramos"]] == [1, 2]
    assert all(t["estado"] == "ok" for t in estado["tramos"])
    assert all(len(t["geometria"]) >= 2 for t in estado["tramos"])
    assert estado["resumen"] == {
        "dias": 2,
        "paradas": 4,
        "tramos": 2,
        "tramos_calculados": 2,
        "tramos_sin_ruta": 0,
        "distancia_total_m": 2400.0,
        "duracion_total_s": 1800.0,
    }
    assert avisos == []

    # Segunda llamada: el YAML no ha cambiado y se reutiliza el estado sin red.
    estado2, reutilizado2, _, _ = preparar_archivo(ruta, simulador.servicio())
    assert reutilizado2 is True
    assert estado2["generado"] == estado["generado"]
    assert simulador.contar("nominatim") == 4
    assert simulador.contar("/route/v1/") == 2

    # Cambiar solo el título invalida la huella, pero la red sigue en caché.
    ruta.write_text(ruta.read_text(encoding="utf-8").replace("Escapada de prueba", "Otro título"), encoding="utf-8", newline="\n")
    estado3, reutilizado3, _, _ = preparar_archivo(ruta, simulador.servicio())
    assert reutilizado3 is False
    assert estado3["huella"] != estado["huella"]
    assert simulador.contar("nominatim") == 4
    assert simulador.contar("/route/v1/") == 2


def test_vista_publica_omite_geometrias(tmp_path):
    simulador = RedSimulada(tmp_path)
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo())
    estado, _, _, _ = preparar_archivo(ruta, simulador.servicio())
    vista = vista_publica_estado(estado)
    assert all("geometria" not in t for t in vista["tramos"])
    assert all(t["puntos_geometria"] >= 2 for t in vista["tramos"])
    assert vista["resumen"]["paradas"] == 3
    assert [p["id"] for p in vista["paradas"]] == ["parada-1", "parada-2", "parada-3"]


def test_coordenadas_explicitas_no_llaman_a_nominatim(tmp_path):
    simulador = RedSimulada(tmp_path)
    texto = """
titulo: "Coordenadas"
perfil: a_pie
paradas:
  - { id: a, nombre: "Punto A", lat: 37.176, lon: -3.588, direccion: "Calle A" }
  - { id: b, nombre: "Punto B", lat: 37.180, lon: -3.592 }
"""
    ruta = escribir_viaje(tmp_path, texto)
    estado, _, _, _ = preparar_archivo(ruta, simulador.servicio())
    assert simulador.contar("nominatim") == 0
    assert simulador.contar("/route/v1/") == 1
    assert estado["paradas"]["a"]["fuente"] == "yaml"
    assert estado["paradas"]["a"]["direccion"] == "Calle A"
    assert estado["paradas"]["b"]["direccion"] is None


def test_errores_de_geocodificacion_se_agregan(tmp_path):
    simulador = RedSimulada(tmp_path, lugares={})
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo())
    with pytest.raises(ErrorServicio) as info:
        preparar_archivo(ruta, simulador.servicio())
    assert info.value.codigo == 3
    assert len(info.value.errores) == 3
    assert all(e["campo"].startswith("paradas[id=") for e in info.value.errores)
    assert not ruta_estado(ruta).exists()


def test_fallo_de_rutas_genera_linea_recta_y_aviso(tmp_path):
    simulador = RedSimulada(tmp_path)
    simulador.fallar_rutas = True
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo())
    estado, _, _, avisos = preparar_archivo(ruta, simulador.servicio())
    assert len(estado["tramos"]) == 2
    assert all(t["estado"] == "recto" for t in estado["tramos"])
    assert estado["resumen"]["tramos_sin_ruta"] == 2
    assert estado["resumen"]["distancia_total_m"] == 0.0
    assert len(avisos) == 2
    assert any("Día 1" in a for a in avisos)
    # El PDF puede seguir generándose con esos avisos.
    assert leer_estado(ruta)["resumen"]["tramos_calculados"] == 0


def test_modo_sin_red_usa_cache(tmp_path):
    simulador = RedSimulada(tmp_path)
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo())
    preparar_archivo(ruta, simulador.servicio())
    peticiones_antes = len(simulador.peticiones)

    otra_carpeta = tmp_path / "copia"
    otra_carpeta.mkdir()
    ruta_copia = otra_carpeta / "viaje.yaml"
    ruta_copia.write_text(ruta.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    estado, _, _, _ = preparar_archivo(ruta_copia, simulador.servicio(sin_red=True))
    assert estado["resumen"]["tramos_calculados"] == 2
    assert len(simulador.peticiones) == peticiones_antes


def test_estado_corrupto_se_regenera(tmp_path):
    simulador = RedSimulada(tmp_path)
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo())
    preparar_archivo(ruta, simulador.servicio())
    ruta_estado(ruta).write_text("{corrupto", encoding="utf-8")
    assert leer_estado(ruta) is None
    estado, reutilizado, _, _ = preparar_archivo(ruta, simulador.servicio())
    assert reutilizado is False
    assert estado["resumen"]["paradas"] == 3
    assert json.loads(ruta_estado(ruta).read_text(encoding="utf-8"))["perfil"] == "a_pie"


def test_cambio_de_perfil_invalida_estado_y_recalcula(tmp_path):
    simulador = RedSimulada(tmp_path)
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo(perfil="a_pie"))
    preparar_archivo(ruta, simulador.servicio())
    assert simulador.contar("/route/v1/") == 2
    ruta.write_text(ruta.read_text(encoding="utf-8").replace("perfil: a_pie", "perfil: bici"), encoding="utf-8", newline="\n")
    estado, reutilizado, _, _ = preparar_archivo(ruta, simulador.servicio())
    assert reutilizado is False
    assert estado["perfil"] == "bici"
    assert simulador.contar("/route/v1/") == 4


def test_estado_parcial_no_se_reutiliza(tmp_path):
    simulador = RedSimulada(tmp_path)
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo())
    preparar_archivo(ruta, simulador.servicio())
    estado = leer_estado(ruta)
    del estado["paradas"]["parada-2"]
    ruta_estado(ruta).write_text(json.dumps(estado), encoding="utf-8")
    _, reutilizado, _, _ = preparar_archivo(ruta, simulador.servicio())
    assert reutilizado is False


def test_forzar_reprepara_sin_red_si_hay_cache(tmp_path):
    simulador = RedSimulada(tmp_path)
    ruta = escribir_viaje(tmp_path, texto_viaje_minimo())
    preparar_archivo(ruta, simulador.servicio())
    estado, reutilizado, _, _ = preparar_archivo(ruta, simulador.servicio(sin_red=True), forzar=True)
    assert reutilizado is False
    assert estado["resumen"]["tramos_calculados"] == 2
