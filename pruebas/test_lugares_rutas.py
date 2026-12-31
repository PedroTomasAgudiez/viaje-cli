import httpx
import pytest

from viaje.errores import ErrorServicio
from viaje.lugares import geocodificar
from viaje.rutas import calcular_tramo, simplificar_geometria

from conftest import RedSimulada


def test_geocodificar_exito_y_cache(tmp_path):
    simulador = RedSimulada(tmp_path, teselas=False)
    servicio = simulador.servicio()
    resultado = geocodificar("Alhambra, Granada, España", servicio)
    assert resultado["lat"] == pytest.approx(37.176055)
    assert resultado["lon"] == pytest.approx(-3.588110)
    assert resultado["fuente"] == "nominatim"
    assert "simulado" in resultado["direccion"]
    assert simulador.contar("nominatim") == 1

    segundo = geocodificar("  alhambra,   granada, españa ", servicio)
    assert segundo["fuente"] == "cache"
    assert segundo["lat"] == pytest.approx(37.176055)
    assert simulador.contar("nominatim") == 1


def test_geocodificar_no_encontrado(tmp_path):
    servicio = RedSimulada(tmp_path, teselas=False).servicio()
    with pytest.raises(ErrorServicio) as info:
        geocodificar("Lugar inexistente, Marte", servicio)
    assert info.value.codigo == 3
    assert "No se encontró" in str(info.value)
    assert "lat/lon" in str(info.value)


def test_geocodificar_sin_red_sin_cache(tmp_path):
    servicio = RedSimulada(tmp_path, teselas=False).servicio(sin_red=True)
    with pytest.raises(ErrorServicio) as info:
        geocodificar("Alhambra, Granada, España", servicio)
    assert "sin conexión" in str(info.value)


def test_geocodificar_sin_red_usa_cache(tmp_path):
    simulador = RedSimulada(tmp_path, teselas=False)
    geocodificar("Alhambra, Granada, España", simulador.servicio())
    resultado = geocodificar("Alhambra, Granada, España", simulador.servicio(sin_red=True))
    assert resultado["fuente"] == "cache"
    assert resultado["lat"] == pytest.approx(37.176055)


def test_geocodificar_errores_http_y_json(tmp_path):
    simulador = RedSimulada(tmp_path, teselas=False)
    simulador.fallar_nominatim = True
    with pytest.raises(ErrorServicio) as info:
        geocodificar("Alhambra, Granada, España", simulador.servicio())
    assert "HTTP 503" in str(info.value)

    def handler(peticion):
        return httpx.Response(200, text="esto no es json")

    cliente = httpx.Client(transport=httpx.MockTransport(handler))
    from viaje.red import ServicioRed

    servicio = ServicioRed(simulador.ajustes(), cliente=cliente)
    with pytest.raises(ErrorServicio) as info:
        geocodificar("Algo", servicio)
    assert "respuesta no válida" in str(info.value)


def test_calcular_tramo_exito_y_cache(tmp_path):
    simulador = RedSimulada(tmp_path, teselas=False, distancia_m=1500, duracion_s=1100)
    servicio = simulador.servicio()
    origen = (37.176055, -3.588110)
    destino = (37.181041, -3.592662)
    tramo = calcular_tramo(origen, destino, "a_pie", servicio)
    assert tramo["estado"] == "ok"
    assert tramo["fuente"] == "osrm"
    assert tramo["distancia_m"] == 1500
    assert tramo["duracion_s"] == 1100
    assert tramo["aviso"] is None
    assert tramo["geometria"][0] == [origen[0], origen[1]]
    assert tramo["geometria"][-1] == [destino[0], destino[1]]
    assert len(tramo["geometria"]) == 3
    assert simulador.contar("/route/v1/") == 1

    segundo = calcular_tramo(origen, destino, "a_pie", servicio)
    assert segundo["fuente"] == "cache"
    assert segundo["estado"] == "ok"
    assert simulador.contar("/route/v1/") == 1

    # Otro perfil no reutiliza la caché del anterior.
    tercero = calcular_tramo(origen, destino, "coche", servicio)
    assert tercero["fuente"] == "osrm"
    assert simulador.contar("/route/v1/") == 2


def test_calcular_tramo_mismo_punto(tmp_path):
    simulador = RedSimulada(tmp_path, teselas=False)
    tramo = calcular_tramo((37.1, -3.6), (37.1, -3.6), "a_pie", simulador.servicio())
    assert tramo["estado"] == "ok"
    assert tramo["distancia_m"] == 0
    assert tramo["duracion_s"] == 0
    assert tramo["geometria"] == [[37.1, -3.6]]
    assert tramo["fuente"] == "local"
    assert simulador.contar("/route/v1/") == 0


def test_calcular_tramo_sin_ruta_osrm(tmp_path):
    simulador = RedSimulada(tmp_path, teselas=False)

    def handler(peticion):
        return httpx.Response(200, json={"code": "NoRoute", "routes": []})

    simulador.ruta_personalizada = handler
    tramo = calcular_tramo((37.1, -3.6), (37.2, -3.5), "coche", simulador.servicio())
    assert tramo["estado"] == "recto"
    assert tramo["distancia_m"] is None
    assert tramo["duracion_s"] is None
    assert tramo["geometria"] == [[37.1, -3.6], [37.2, -3.5]]
    assert "no encontró una ruta" in tramo["aviso"]
    assert tramo["fuente"] == "recto"
    # No se cachean fallos.
    assert simulador.contar("/route/v1/") == 1
    calcular_tramo((37.1, -3.6), (37.2, -3.5), "coche", simulador.servicio())
    assert simulador.contar("/route/v1/") == 2


def test_calcular_tramo_errores_de_red(tmp_path):
    simulador = RedSimulada(tmp_path, teselas=False)
    simulador.fallar_rutas = True
    tramo = calcular_tramo((37.1, -3.6), (37.2, -3.5), "coche", simulador.servicio())
    assert tramo["estado"] == "recto"
    assert "HTTP 500" in tramo["aviso"]

    def handler_timeout(peticion):
        raise httpx.ReadTimeout("agotado", request=peticion)

    simulador.ruta_personalizada = handler_timeout
    tramo = calcular_tramo((37.1, -3.6), (37.2, -3.5), "coche", simulador.servicio())
    assert tramo["estado"] == "recto"
    assert "tiempo de espera" in tramo["aviso"]

    def handler_json_malo(peticion):
        return httpx.Response(200, text="<html>error</html>")

    simulador.ruta_personalizada = handler_json_malo
    tramo = calcular_tramo((37.1, -3.6), (37.2, -3.5), "coche", simulador.servicio())
    assert tramo["estado"] == "recto"
    assert "respuesta no válida" in tramo["aviso"]

    def handler_geometria_mala(peticion):
        return httpx.Response(200, json={"code": "Ok", "routes": [{"distance": 10, "duration": 5, "geometry": {"coordinates": [[1, 2]]}}]})

    simulador.ruta_personalizada = handler_geometria_mala
    tramo = calcular_tramo((37.1, -3.6), (37.2, -3.5), "coche", simulador.servicio())
    assert tramo["estado"] == "recto"
    assert "suficientes puntos" in tramo["aviso"]


def test_calcular_tramo_sin_red(tmp_path):
    simulador = RedSimulada(tmp_path, teselas=False)
    tramo = calcular_tramo((37.1, -3.6), (37.2, -3.5), "coche", simulador.servicio(sin_red=True))
    assert tramo["estado"] == "recto"
    assert "sin conexión" in tramo["aviso"]
    assert simulador.contar("/route/v1/") == 0


def test_simplificar_geometria():
    # Tres puntos casi colineales: el intermedio se elimina.
    puntos = [[37.0, -3.0], [37.001, -3.00001], [37.002, -3.0]]
    assert simplificar_geometria(puntos, tolerancia_m=5) == [[37.0, -3.0], [37.002, -3.0]]
    # Un punto que se desvía claramente se conserva.
    puntos = [[37.0, -3.0], [37.001, -2.997], [37.002, -3.0]]
    assert len(simplificar_geometria(puntos, tolerancia_m=5)) == 3
    # Extremos y listas cortas se conservan.
    assert simplificar_geometria([[37.0, -3.0]], 5) == [[37.0, -3.0]]
    assert simplificar_geometria([[37.0, -3.0], [37.1, -3.1]], 5) == [[37.0, -3.0], [37.1, -3.1]]
