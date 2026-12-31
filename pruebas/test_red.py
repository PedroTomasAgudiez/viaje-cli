import os
import time

import httpx
import pytest

from viaje.errores import ErrorSinRed
from viaje.red import (
    OSRM_POR_DEFECTO,
    TTL_TESELAS,
    Ajustes,
    ServicioRed,
)


def ajustes(tmp_path, **cambios):
    datos = dict(
        cache_dir=tmp_path / "cache",
        user_agent="viaje-cli-pruebas/0.1",
        espera_nominatim=0.0,
        espera_osrm=0.0,
        osrm_urls=dict(OSRM_POR_DEFECTO),
    )
    datos.update(cambios)
    return Ajustes(**datos)


def test_ajustes_desde_entorno(monkeypatch, tmp_path):
    monkeypatch.setenv("VIAJE_CACHE_DIR", str(tmp_path / "otra-cache"))
    monkeypatch.setenv("VIAJE_TILE_URL", "https://teselas.ejemplo/{z}/{x}/{y}.png")
    monkeypatch.setenv("VIAJE_OSRM_COCHE", "https://rutas.ejemplo/")
    monkeypatch.setenv("VIAJE_OSRM_PIE", "https://pie.ejemplo/")
    monkeypatch.delenv("VIAJE_OSRM_A_PIE", raising=False)
    monkeypatch.setenv("VIAJE_TIMEOUT", "7.5")
    monkeypatch.setenv("VIAJE_ESPERA_NOMINATIM", "0.2")
    monkeypatch.setenv("VIAJE_ESPERA_TESELAS", "0.05")
    monkeypatch.setenv("VIAJE_ESPERA_REINTENTO_TESELA", "0.4")
    monkeypatch.setenv("VIAJE_USER_AGENT", "agente-prueba/1.0")
    cfg = Ajustes.desde_entorno(sin_red=True)
    assert cfg.cache_dir == tmp_path / "otra-cache"
    assert cfg.tile_url == "https://teselas.ejemplo/{z}/{x}/{y}.png"
    assert cfg.osrm_urls["coche"] == "https://rutas.ejemplo"
    assert cfg.osrm_urls["a_pie"] == "https://pie.ejemplo"
    assert cfg.timeout == 7.5
    assert cfg.espera_nominatim == 0.2
    assert cfg.espera_teselas == 0.05
    assert cfg.espera_reintento_tesela == 0.4
    assert cfg.user_agent == "agente-prueba/1.0"
    assert cfg.sin_red is True

    monkeypatch.setenv("VIAJE_TIMEOUT", "no-es-numero")
    assert Ajustes.desde_entorno().timeout == 20.0


def test_cache_json_ttl_y_seguridad(tmp_path):
    servicio = ServicioRed(ajustes(tmp_path))
    assert servicio.leer_cache("geocodificacion/a.json", 100) is None
    servicio.guardar_cache("geocodificacion/a.json", {"lat": 1, "lon": 2})
    assert servicio.leer_cache("geocodificacion/a.json", 100) == {"lat": 1, "lon": 2}
    # Sin caducidad
    assert servicio.leer_cache("geocodificacion/a.json", None) == {"lat": 1, "lon": 2}
    # Forzamos una marca de guardado antigua para comprobar la caducidad.
    ruta = servicio._ruta_cache("geocodificacion/a.json")
    import json

    paquete = json.loads(ruta.read_text(encoding="utf-8"))
    paquete["guardado"] = time.time() - 1000
    ruta.write_text(json.dumps(paquete), encoding="utf-8")
    assert servicio.leer_cache("geocodificacion/a.json", 100) is None
    # Archivo corrupto
    ruta.write_text("{no-json", encoding="utf-8")
    assert servicio.leer_cache("geocodificacion/a.json", None) is None
    # Claves fuera de la caché
    with pytest.raises(ValueError):
        servicio.leer_cache("../fuera.json", None)
    with pytest.raises(ValueError):
        servicio.leer_cache("sub/../../fuera.json", None)
    with pytest.raises(ValueError):
        servicio.leer_cache("/absoluta/fuera.json", None)


def test_cache_teselas(tmp_path):
    servicio = ServicioRed(ajustes(tmp_path))
    assert servicio.leer_tesela(15, 1, 2) is None
    servicio.guardar_tesela(15, 1, 2, b"contenido-png")
    assert servicio.leer_tesela(15, 1, 2) == b"contenido-png"
    ruta = servicio._ruta_cache(servicio._clave_tesela(15, 1, 2))
    antiguo = time.time() - TTL_TESELAS - 100
    os.utime(ruta, (antiguo, antiguo))
    assert servicio.leer_tesela(15, 1, 2) is None
    assert servicio.leer_tesela(15, 1, 2, ttl_s=None) == b"contenido-png"


def test_get_y_modo_sin_red(tmp_path):
    peticiones = []

    def handler(peticion):
        peticiones.append(peticion)
        return httpx.Response(200, json={"ok": True})

    cliente = httpx.Client(transport=httpx.MockTransport(handler))
    servicio = ServicioRed(ajustes(tmp_path), cliente=cliente)
    respuesta = servicio.get("https://ejemplo.test/datos", params={"a": "1"})
    assert respuesta.json() == {"ok": True}
    assert len(peticiones) == 1
    assert peticiones[0].url.params["a"] == "1"
    servicio.cerrar()
    # El cliente es externo: no se cierra por nuestra cuenta.
    assert not cliente.is_closed
    cliente.close()

    servicio_sin_red = ServicioRed(ajustes(tmp_path), sin_red=True)
    with pytest.raises(ErrorSinRed):
        servicio_sin_red.get("https://ejemplo.test/datos")


def test_cliente_propio_se_cierra(tmp_path):
    with ServicioRed(ajustes(tmp_path)) as servicio:
        assert servicio._propio is True
        cliente = servicio._cliente_http()
        assert not cliente.is_closed
    # Tras cerrar, el cliente propio queda cerrado.
    interno = servicio._cliente
    assert interno is None or interno.is_closed


def test_turnos_no_bloquean_si_no_hace_falta(tmp_path):
    servicio = ServicioRed(ajustes(tmp_path))
    inicio = time.monotonic()
    servicio.reservar_turno_persistente("nominatim", 0.0)
    servicio.esperar_turno_memoria("osrm", 0.0)
    assert time.monotonic() - inicio < 0.5
    # Un turno persistente con marca antigua no espera.
    ruta = servicio._ruta_cache("turnos/nominatim.txt")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(str(time.time() - 10), encoding="utf-8")
    servicio.reservar_turno_persistente("nominatim", 0.2)
    assert time.time() - float(ruta.read_text(encoding="utf-8")) < 2
