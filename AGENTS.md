# AGENTS.md — instrucciones para agentes de IA

Este repositorio contiene **viaje-cli**, una CLI en Python que convierte un viaje YAML en **assets** (mapas PNG/SVG, `datos.json`, `ruta.geojson`, `assets.json`) para que la IA o una persona maquete el PDF del viaje. La herramienta **no planifica el viaje ni maqueta el PDF**.

## Contexto rápido

- Comando: `viaje` (equivale a `python -m viaje` si el paquete no está instalado).
- Código fuente: `src/viaje/`. Datos internos (esquema y plantilla): `src/viaje/datos/`.
- Módulos clave: `modelo.py` (validación), `lugares.py` / `rutas.py` / `red.py` (red y caché), `preparar.py` (estado), `mapas.py` (PNG y SVG), `activos.py` (kit de assets), `cli.py`.
- Pruebas: `pruebas/` (pytest; la red se simula con `httpx.MockTransport`).
- Documentación: `README.md` y `docs/guia-viaje.md`.
- Skill de planificación y maquetación: `.opencode/skills/planificar-viajes/SKILL.md`.
- Repositorio local por ahora: **no inicialices Git, no hagas commits ni publiques** salvo que el usuario lo pida expresamente.

## Entorno y comandos

- Si existe `.venv`, usa su Python (`\.venv\Scripts\python.exe` en Windows; `.venv/bin/python` en Linux/macOS).
- Instalación editable: `python -m pip install -e ".[dev]"`.
- Sin instalación: en PowerShell, `$env:PYTHONPATH = "src"; python -m viaje ...`.
- Pruebas: `python -m pytest -q`. No necesitan internet ni navegador.
- La CLI tiene salida legible y `--json` para máquinas. En flujos automatizados usa `--json` y comprueba `ok` y el código de salida.

## Reglas del proyecto

- Idioma del código, la documentación, los mensajes de error y los ejemplos: **español**.
- No añadas dependencias sin necesidad. Las actuales son `httpx`, `Pillow`, `PyYAML` y `pytest` (desarrollo).
- No uses claves de API ni servicios de pago. Los agentes no llaman a ningún modelo desde la CLI.
- La CLI **no debe generar PDFs ni incluir plantillas/estilos de maquetación**. Su salida son assets y datos (mapas, capas base con proyección, rutas SVG transparentes, JSON/GeoJSON y manifiesto).
- `--limpiar` solo puede borrar mapas/rutas listados en el manifiesto anterior con ruta relativa segura dentro de `mapas/` o `rutas/` de la carpeta de salida; nunca debe tocar `datos.json`, `ruta.geojson`, otras carpetas ni archivos ajenos. Mantén esa garantía en cualquier cambio.
- Respeta las políticas de uso de OpenStreetMap, Nominatim y OSRM: caché, límites de peticiones, User-Agent identificable y atribución visible en los mapas y en `assets.json`.
- Las pruebas no deben hacer peticiones reales a internet. Usa `RedSimulada` de `pruebas/conftest.py` o `httpx.MockTransport`.
- No edites `.viaje/estado.json` a mano ni lo incluyas en el repositorio: es estado derivado e ignorado por `.gitignore`.
- No incluyas assets generados en la raíz, cachés ni entornos virtuales en el control de versiones; las muestras de `docs/ejemplos/` referenciadas por el README sí se conservan.
- Mantén la compatibilidad con Python 3.11+ y con Windows, Linux y macOS.

## Planificar un viaje y preparar sus assets

Cuando el usuario pida un viaje, itinerario, mapa de ruta o un PDF de viaje, carga y sigue la skill `.opencode/skills/planificar-viajes/SKILL.md`. Resumen:

1. Recoge los datos imprescindibles (destino, días o fechas, viajeros, medio de transporte, ritmo, presupuesto, tipo de documento). Si pide una propuesta rápida, asume supuestos razonables y decláralos.
2. Planifica el viaje y escribe `viajes/<slug>/viaje.yaml` según `docs/guia-viaje.md` (o parte de `viaje nuevo`). Usa `consulta` precisas con ciudad y país; no inventes coordenadas.
3. Valida, prepara y genera los assets:
   - `viaje validar viajes/<slug>/viaje.yaml --json`
   - `viaje preparar viajes/<slug>/viaje.yaml --json`
   - `viaje assets viajes/<slug>/viaje.yaml --salida-dir viajes/<slug>/assets --mapas viaje,dias --formatos png,svg --extras rutas,capas --json`
   Elige `--extras` (`rutas`, `capas`), `--etiquetas` (`numeros`, `nombres`, `ninguna`) y `--estilo` (`color`, `gris`) según el diseño; añade `--limpiar` si regeneras en la misma carpeta. Corrige errores y revisa avisos (tramos sin ruta, días sin paradas, mapas esquemáticos, distancias desproporcionadas).
4. **Maqueta tú el PDF** (la CLI no lo hace): lee `assets.json`, `datos.json` y `ruta.geojson`, elige qué mapas, capas base, rutas transparentes y datos usar y compón el documento con tu propio sistema (HTML/CSS + impresión, LaTeX, etc.). Usa `proyeccion.paradas` del manifiesto para superponer etiquetas propias sobre una capa base, `colores.por_dia` para la paleta, `enlaces` para URLs/QR y conserva la atribución de OpenStreetMap (también si usas rutas transparentes).
5. Si es posible, revisa el PDF final visualmente y entrega la ruta del PDF, la carpeta de assets, un resumen breve y las salvedades (horarios/precios no verificados, tiempos estimados, tramos sin ruta o mapas esquemáticos).

Si el usuario cambia el plan, edita el YAML y regenera (`preparar`/`assets`); el estado y el manifiesto se actualizan solos.

## Cambios en el código

- Sigue la estructura existente: modelo/validación en `modelo.py`, red y caché en `red.py`, mapas en `mapas.py`, kit de assets en `activos.py`, CLI en `cli.py`.
- Añade o actualiza pruebas en `pruebas/` para cada cambio de comportamiento.
- Actualiza `docs/guia-viaje.md` y `README.md` si cambias campos del YAML, assets, comandos, variables de entorno o comportamiento visible.
- Antes de dar por terminado un cambio, ejecuta `python -m pytest -q` y revisa al menos un mapa PNG y un SVG generados.
