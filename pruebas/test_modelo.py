from datetime import date
from pathlib import Path

import pytest
import yaml

from viaje.errores import ErrorValidacion
from viaje.modelo import cargar_viaje, parsear_viaje

from conftest import EJEMPLO_GRANADA, escribir_viaje, texto_viaje_minimo


def base() -> dict:
    return yaml.safe_load(texto_viaje_minimo())


def errores(datos: dict) -> list[dict]:
    with pytest.raises(ErrorValidacion) as info:
        parsear_viaje(datos)
    return info.value.errores


def campos(datos: dict) -> set[str]:
    return {e["campo"] for e in errores(datos)}


def test_ejemplo_granada_es_valido():
    viaje, avisos = cargar_viaje(EJEMPLO_GRANADA)
    assert viaje.titulo == "Granada en 2 días"
    assert viaje.perfil == "a_pie"
    assert viaje.viajeros == 2
    assert [d.numero for d in viaje.dias] == [1, 2]
    assert [p.id for p in viaje.paradas] == [
        "alhambra",
        "mirador-san-nicolas",
        "catedral",
        "san-jeronimo",
        "parque-ciencias",
    ]
    assert [p.indice for p in viaje.paradas] == [1, 2, 3, 4, 5]
    assert viaje.dias[0].fecha == date(2027, 4, 10)
    assert viaje.dias[1].fecha == date(2027, 4, 11)
    assert viaje.total_presupuesto == pytest.approx(231.0)
    assert avisos == []


def test_minimo_aplica_valores_por_defecto():
    datos = {"titulo": "Solo ida", "paradas": [{"nombre": "Alhambra", "consulta": "Alhambra, Granada, España"}]}
    viaje, avisos = parsear_viaje(datos)
    assert viaje.perfil == "coche"
    assert viaje.viajeros == 1
    assert viaje.moneda == "EUR"
    assert viaje.paradas[0].id == "parada-1"
    assert viaje.paradas[0].dia == 1
    assert viaje.dias[0].numero == 1
    assert avisos == []


def test_alias_de_perfil():
    datos = base()
    datos["perfil"] = "A Pie"
    viaje, _ = parsear_viaje(datos)
    assert viaje.perfil == "a_pie"
    datos["perfil"] = "bicicleta"
    assert parsear_viaje(datos)[0].perfil == "bici"


def test_la_configuracion_de_pdf_ya_no_pertenece_al_esquema():
    datos = base()
    datos["pdf"] = {"secciones": ["portada"]}
    assert "pdf" in campos(datos)


def test_ids_automaticos_sin_colisiones():
    datos = base()
    del datos["paradas"][0]["id"]
    del datos["paradas"][1]["id"]
    viaje, _ = parsear_viaje(datos)
    ids = [p.id for p in viaje.paradas]
    assert ids == ["parada-1", "parada-2", "parada-3"]

    # Si «parada-1» ya está ocupado, el automático no lo reutiliza.
    datos = base()
    datos["paradas"][0]["id"] = "parada-1"
    del datos["paradas"][1]["id"]
    datos["paradas"][2]["id"] = "otra"
    viaje, _ = parsear_viaje(datos)
    ids = [p.id for p in viaje.paradas]
    assert ids[1] == "parada-2"
    assert len(ids) == len(set(ids))


def test_orden_por_dia_y_indices():
    datos = base()
    datos["paradas"][2]["dia"] = 2
    datos["paradas"][1]["dia"] = 2
    viaje, _ = parsear_viaje(datos)
    assert [(p.id, p.dia, p.indice) for p in viaje.paradas] == [
        ("parada-1", 1, 1),
        ("parada-2", 2, 2),
        ("parada-3", 2, 3),
    ]
    assert [d.numero for d in viaje.dias] == [1, 2]


def test_dia_sin_metadatos_se_crea_con_aviso():
    datos = base()
    datos["dias"] = [{"numero": 1, "titulo": "Primero"}]
    datos["paradas"][2]["dia"] = 2
    viaje, avisos = parsear_viaje(datos)
    assert [d.numero for d in viaje.dias] == [1, 2]
    assert any("día 2 no estaba en «dias»" in a for a in avisos)
    assert viaje.dias[1].fecha == date(2027, 5, 2)


def test_numeros_de_dia_no_consecutivos():
    datos = base()
    datos["fechas"]["fin"] = "2027-05-03"
    datos["dias"] = [{"numero": 1}, {"numero": 3}]
    datos["paradas"][2]["dia"] = 3
    _, avisos = parsear_viaje(datos)
    assert any("no son consecutivos" in a for a in avisos)
    assert not any("no tiene paradas ni notas" in a for a in avisos)


def test_aviso_dia_sin_paradas_ni_notas():
    datos = base()
    datos["dias"] = [{"numero": 1}, {"numero": 2}]
    datos["paradas"][2]["dia"] = 1
    viaje, avisos = parsear_viaje(datos)
    assert any("día 2 no tiene paradas ni notas" in a for a in avisos)
    assert [d.numero for d in viaje.dias] == [1, 2]


def test_fechas_automaticas_fuera_de_rango():
    datos = base()
    datos["paradas"][2]["dia"] = 3
    assert "dias[3].fecha" in campos(datos)


def test_fecha_explicita_fuera_de_rango():
    datos = base()
    datos["dias"] = [{"numero": 1, "fecha": "2027-06-01"}]
    assert "dias[1].fecha" in campos(datos)


def test_rango_de_fechas_invertido():
    datos = base()
    datos["fechas"] = {"inicio": "2027-05-02", "fin": "2027-05-01"}
    assert "fechas.fin" in campos(datos)


def test_horas_se_normalizan():
    datos = base()
    datos["paradas"][0]["llegada"] = "9:05"
    datos["paradas"][0]["salida"] = "13:30"
    viaje, _ = parsear_viaje(datos)
    assert viaje.paradas[0].llegada == "09:05"
    assert viaje.paradas[0].horario == "09:05 – 13:30"


def test_hora_sin_comillas_es_error():
    datos = base()
    datos["paradas"][0]["llegada"] = 900
    assert "paradas[0].llegada" in campos(datos)


def test_errores_basicos_de_estructura():
    assert errores({"paradas": []})
    assert "titulo" in campos({"paradas": [{"nombre": "X"}]})
    assert "paradas" in campos({"titulo": "X"})
    assert "desconocido" in campos({"titulo": "X", "paradas": [{"nombre": "X"}], "desconocido": 1})
    with pytest.raises(ErrorValidacion):
        parsear_viaje(["no", "es", "un", "objeto"])


def test_campos_desconocidos_en_parada():
    datos = base()
    datos["paradas"][0]["color"] = "rojo"
    assert "paradas[0].color" in campos(datos)


def test_coordenadas_incompletas_o_fuera_de_rango():
    datos = base()
    datos["paradas"][0]["lat"] = 37.1
    assert "paradas[0]" in campos(datos)
    datos = base()
    datos["paradas"][0]["lat"] = 95
    datos["paradas"][0]["lon"] = -3.6
    assert "paradas[0].lat" in campos(datos)
    datos = base()
    datos["paradas"][0]["lat"] = 37.1
    datos["paradas"][0]["lon"] = -200
    assert "paradas[0].lon" in campos(datos)


def test_parada_solo_con_coordenadas_es_valida():
    datos = {"titulo": "X", "paradas": [{"nombre": "Punto", "lat": 37.1, "lon": -3.6}]}
    viaje, _ = parsear_viaje(datos)
    assert viaje.paradas[0].tiene_coordenadas


def test_ids_invalidos_y_repetidos():
    datos = base()
    datos["paradas"][0]["id"] = "Con Espacios"
    assert "paradas[0].id" in campos(datos)
    datos = base()
    datos["paradas"][1]["id"] = datos["paradas"][0]["id"]
    assert "paradas[1].id" in campos(datos)


def test_presupuesto_por_persona_y_validacion():
    datos = base()
    datos["viajeros"] = 3
    viaje, _ = parsear_viaje(datos)
    assert viaje.total_presupuesto == pytest.approx(10 * 3 + 35)
    datos = base()
    datos["presupuesto"][0]["importe"] = "diez"
    assert "presupuesto[0].importe" in campos(datos)
    datos = base()
    datos["presupuesto"][0]["por_persona"] = "sí"
    assert "presupuesto[0].por_persona" in campos(datos)


def test_moneda_invalida():
    datos = base()
    datos["moneda"] = "euros"
    assert "moneda" in campos(datos)


def test_cargar_viaje_errores_de_archivo(tmp_path: Path):
    with pytest.raises(ErrorValidacion):
        cargar_viaje(tmp_path / "no-existe.yaml")
    ruta = tmp_path / "mal.yaml"
    ruta.write_text("titulo: [sin cerrar\n", encoding="utf-8")
    with pytest.raises(ErrorValidacion) as info:
        cargar_viaje(ruta)
    assert "YAML" in info.value.errores[0]["mensaje"]
    ruta2 = tmp_path / "vacio.yaml"
    ruta2.write_text("", encoding="utf-8")
    with pytest.raises(ErrorValidacion):
        cargar_viaje(ruta2)
    ruta3 = escribir_viaje(tmp_path, texto_viaje_minimo())
    viaje, _ = cargar_viaje(ruta3)
    assert viaje.titulo == "Escapada de prueba"
