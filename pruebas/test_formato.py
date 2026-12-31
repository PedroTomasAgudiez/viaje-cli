from datetime import date

from viaje.formato import (
    deduplicar,
    formato_distancia,
    formato_dinero,
    formato_duracion,
    limitar_texto,
    normalizar_textos,
    numero_es,
    rango_fechas,
    slugificar,
)


def test_numero_es():
    assert numero_es(1234.5) == "1.234,50"
    assert numero_es(-1234.567, 3) == "-1.234,567"
    assert numero_es(0, 0) == "0"


def test_formato_distancia():
    assert formato_distancia(None) == "—"
    assert formato_distancia(0) == "0 m"
    assert formato_distancia(983.4) == "983 m"
    assert formato_distancia(1484.5) == "1,5 km"
    assert formato_distancia(14840) == "14,8 km"
    assert formato_distancia(148400) == "148 km"


def test_formato_duracion():
    assert formato_duracion(None) == "—"
    assert formato_duracion(0) == "0 min"
    assert formato_duracion(900) == "15 min"
    assert formato_duracion(3600) == "1 h"
    assert formato_duracion(4325.7) == "1 h 12 min"
    assert formato_duracion(90000) == "1 d 1 h"


def test_formato_dinero():
    assert formato_dinero(231, "EUR") == "231,00 €"
    assert formato_dinero(1234.5, "usd") == "1.234,50 US$"
    assert formato_dinero(10, "ARS") == "10,00 ARS"


def test_rango_fechas():
    assert rango_fechas(date(2027, 4, 10), date(2027, 4, 10)) == "10 de abril de 2027"
    assert rango_fechas(date(2027, 4, 10), date(2027, 4, 11)) == "10–11 de abril de 2027"
    assert rango_fechas(date(2027, 4, 28), date(2027, 5, 3)) == "28 de abril – 3 de mayo de 2027"
    assert (
        rango_fechas(date(2026, 12, 30), date(2027, 1, 2))
        == "30 de diciembre de 2026 – 2 de enero de 2027"
    )


def test_slugificar():
    assert slugificar("Granada en 2 días") == "granada-en-2-dias"
    assert slugificar("  ¡Ruta / Norte!  ") == "ruta-norte"
    assert slugificar("") == "viaje"


def test_normalizar_textos():
    assert normalizar_textos([" - Uno ", "", "Dos"]) == ["Uno", "Dos"]
    assert normalizar_textos("Primera\n- Segunda\n\nTercera") == ["Primera", "Segunda", "Tercera"]
    assert normalizar_textos(None) == []
    assert normalizar_textos(3) == []


def test_limitar_y_deduplicar():
    assert limitar_texto("una frase bastante larga", 10) == "una frase…"
    assert limitar_texto("corta", 10) == "corta"
    assert deduplicar(["b", "a", "b", "c", "a"]) == ["b", "a", "c"]
