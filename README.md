# viaje-cli

[![CI](https://github.com/PedroTomasAgudiez/viaje-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/PedroTomasAgudiez/viaje-cli/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](pyproject.toml)

**Assets para planes de viaje: mapas, rutas y datos listos para que la IA (o tú) maquete el PDF.**

`viaje-cli` no diseña el viaje ni monta el PDF. Tú o tu agente de IA decidís el itinerario, el diseño y la maquetación; la herramienta convierte los datos del viaje en un **kit de assets** que podéis incrustar en HTML/CSS, LaTeX, InDesign o cualquier otra herramienta:

- mapas **PNG** y **SVG** (generales, por día y por parada) con teselas de OpenStreetMap,
- **capas base** sin ruta ni marcadores y **posiciones en píxeles** de cada parada para superponer etiquetas o chinchetas propias,
- **rutas SVG transparentes** (solo ruta y marcadores) para portadas y composiciones,
- opciones de **etiquetas** (`numeros`, `nombres`, `ninguna`) y **estilo** (`color`, `gris`),
- `datos.json` con el viaje resuelto, totales, presupuesto calculado, paleta y **enlaces útiles** (OSM y Google Maps) por parada y tramo,
- `ruta.geojson` con paradas y tramos para GIS o para lo que quieras dibujar,
- `assets.json` como manifiesto del kit,
- limpieza opcional de assets obsoletos al regenerar (`--limpiar`).

![Mapa general de ejemplo](docs/ejemplos/granada/mapas/mapa-viaje.png)

> Kit de ejemplo completo en [`docs/ejemplos/granada/`](docs/ejemplos/granada/): mapas completos y capas base en PNG/SVG, rutas transparentes, `datos.json`, `ruta.geojson` y `assets.json`.

## Qué problema resuelve

La parte difícil de un PDF de viaje no es el texto: es tener **geocodificación fiable, rutas reales, distancias, tiempos y mapas con buena pinta**. Eso es lo que produce esta CLI.

La parte creativa —elegir los días, los sitios, el orden, el tono y cómo se ve el PDF— se queda en manos de la IA o de la persona que diseña. La herramienta no impone portada, secciones ni plantilla.

## Instalación

Requisitos: Python **3.11 o superior** y conexión a internet la primera vez (después se reutiliza la caché local). No necesita navegador ni LaTeX.

```powershell
python -m venv .venv

# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1

# Linux / macOS
# source .venv/bin/activate

pip install -e ".[dev]"
viaje --version
```

Sin instalar el paquete también puedes ejecutarlo desde el repositorio:

```powershell
$env:PYTHONPATH = "src"   # PowerShell
python -m viaje --version
```

## Inicio rápido

Genera el kit de assets del viaje de ejemplo incluido:

```powershell
viaje assets ejemplos/granada/viaje.yaml --salida-dir assets/granada
```

Resultado:

```text
assets/granada/
├── assets.json              # manifiesto: qué se generó, colores, proyección, avisos y atribución
├── datos.json               # viaje resuelto: paradas, días, tramos, totales, presupuesto y enlaces
├── ruta.geojson             # FeatureCollection: paradas (Point) y tramos (LineString)
├── mapas/
│   ├── mapa-viaje.png
│   ├── mapa-dia-1.png
│   └── mapa-dia-2.png
│   # con --extras capas se añaden mapa-viaje-base.png, mapa-dia-1-base.png, etc.
└── rutas/                   # con --extras rutas
    ├── ruta-viaje.svg
    └── ruta-dia-1.svg ...
```

Otros ejemplos:

```powershell
# Kit completo: viaje, días y paradas, en PNG y SVG, con capas base y rutas transparentes
viaje assets viajes/mi-viaje/viaje.yaml --salida-dir assets/mi-viaje --mapas viaje,dias,paradas --formatos png,svg --extras rutas,capas

# Mapas con nombres junto a los marcadores, estilo gris y tamaño panorámico
viaje assets viajes/mi-viaje/viaje.yaml --salida-dir assets/mi-viaje --etiquetas nombres --estilo gris --ancho 2400 --alto 900

# Regenerar en la misma carpeta eliminando los assets antiguos que ya no formen parte del kit
viaje assets viajes/mi-viaje/viaje.yaml --salida-dir assets/mi-viaje --mapas viaje,dias --limpiar

# Solo datos, sin mapas
viaje assets viajes/mi-viaje/viaje.yaml --salida-dir assets/mi-viaje --mapas ninguno

# Un mapa suelto en SVG de un día concreto, con etiquetas de nombre
viaje mapa viajes/mi-viaje/viaje.yaml --ambito dia:1 --salida mapa-dia-1.svg --etiquetas nombres
```

Crea un `viaje.yaml` nuevo si aún no tienes uno:

```powershell
viaje nuevo viajes/andalucia --titulo "Andalucía en 5 días" --perfil coche
```

## Qué hay dentro del kit

| Archivo | Contenido | Para qué sirve al maquetar |
| --- | --- | --- |
| `assets.json` | Manifiesto con la lista de mapas, formato, ámbito, dimensiones, modo (teselas/esquemático), colores, atribución y avisos. | Que la IA sepa qué assets existen y cómo usarlos sin adivinar. |
| `datos.json` | Título, fechas, perfil, estilo, viajeros, días (fecha, color, paradas, distancia, duración, alojamiento, notas), paradas (coordenadas, dirección, horario, notas, web, enlaces OSM/Google Maps…), tramos (con enlaces de ruta), resumen, presupuesto calculado, notas y checklist. | Rellenar todas las secciones del PDF sin volver a calcular nada. |
| `ruta.geojson` | `FeatureCollection` en WGS84 (`[lon, lat]`): un `Point` por parada y un `LineString` por tramo, con propiedades (día, índices, nombres, distancia, duración, color, enlaces…). | QGIS, mapas propios, gráficos de ruta o validaciones. |
| `mapas/mapa-viaje.png` / `.svg` | Mapa general con todas las paradas numeradas y los tramos por día. | Portada, página de mapa general, cabecera… |
| `mapas/mapa-dia-N.png` / `.svg` | Mapa de un día con sus paradas (con la **numeración global** del viaje) y sus tramos. | Encabezar la sección de cada día. |
| `mapas/mapa-parada-ID.png` / `.svg` | Mapa detallado de una sola parada (opcional con `--mapas paradas`). | Fichas de lugar o miniaturas. |
| `mapas/*-base.png` / `.svg` (con `--extras capas`) | El mismo encuadre sin ruta ni marcadores, con teselas, escala, norte y atribución. | Superponer etiquetas, chinchetas o llamadas propias usando `proyeccion.paradas` del manifiesto. |
| `rutas/ruta-viaje.svg`, `rutas/ruta-dia-N.svg` (con `--extras rutas`) | SVG transparente con solo la ruta y los marcadores (sin teselas, fondo, escala ni norte). | Portadas, separadores y composiciones sobre fondos propios. |

Ejemplo de manifiesto (`assets.json`, recortado):

```json
{
  "version": 1,
  "titulo": "Granada en 2 días",
  "perfil": "a_pie",
  "estilo": "color",
  "etiquetas": "numeros",
  "datos": "datos.json",
  "geojson": "ruta.geojson",
  "extras": ["rutas", "capas"],
  "mapas": [
    {
      "archivo": "mapas/mapa-viaje.png",
      "formato": "png",
      "ambito": "viaje",
      "capa": "completa",
      "ancho": 2000,
      "alto": 1250,
      "modo": "teselas",
      "zoom": 15,
      "proyeccion": {
        "zoom": 15,
        "escala": 1.0,
        "paradas": [
          { "id": "alhambra", "indice": 1, "x": 1320.5, "y": 640.2 }
        ]
      },
      "paradas": ["alhambra", "mirador-san-nicolas", "catedral"],
      "tramos": 2,
      "avisos": []
    }
  ],
  "rutas": [
    {
      "archivo": "rutas/ruta-viaje.svg",
      "formato": "svg",
      "tipo": "ruta",
      "ambito": "viaje",
      "ancho": 2000,
      "alto": 1250,
      "proyeccion": { "zoom": 15, "escala": 1.0, "paradas": [] }
    }
  ],
  "colores": {
    "acento": "#D9480F",
    "tinta": "#14213D",
    "paleta": ["#D9480F", "#1971C2", "#2B8A3E", "..."],
    "por_dia": { "1": "#D9480F", "2": "#1971C2" }
  },
  "atribucion": {
    "mapas": "© OpenStreetMap contributors",
    "rutas": "OSRM / OpenStreetMap",
    "geocodificacion": "Nominatim / OpenStreetMap",
    "licencia_datos": "OpenStreetMap contributors, ODbL 1.0"
  },
  "avisos": []
}
```

- `proyeccion.paradas` da la posición `(x, y)` en píxeles de cada parada **sobre ese mapa** (mismo sistema que `viewBox` en SVG y que los píxeles del PNG). Los mapas base (`capa: "base"`) usan el mismo encuadre que su mapa completo, así que puedes superponer tus propias etiquetas o chinchetas con esas coordenadas.
- `colores.por_dia` son los mismos que usan mapas, rutas y `datos.json`, así que puedes pintar cabeceras, badges y bordes a juego. Con `--estilo gris` toda la paleta y los datos pasan a tonos tinta.
- `rutas` solo aparece con elementos cuando usas `--extras rutas`; del mismo modo, las entradas `capa: "base"` solo están si usas `--extras capas`.

## El archivo de viaje (`viaje.yaml`)

El YAML describe el plan que ha hecho la IA (o tú): paradas, días, horarios, notas, presupuesto… La herramienta solo lo valida, geocodifica y rutea. Un ejemplo mínimo:

```yaml
version: 1
titulo: "Granada en 2 días"
subtitulo: "Dos días a pie por la ciudad nazarí"
zona: "Granada, España"
fechas:
  inicio: 2027-04-10
  fin: 2027-04-11
perfil: a_pie            # coche | a_pie | bici
viajeros: 2
moneda: EUR

paradas:
  - id: alhambra
    nombre: "Alhambra"
    consulta: "Alhambra, Granada, España"
    direccion: "Calle Real de la Alhambra, s/n"
    dia: 1
    llegada: "09:00"
    salida: "13:00"
    categoria: "Monumento"
    coste: 19
    notas:
      - "Entrada reservada para la visita de mañana."
  - id: mirador
    nombre: "Mirador de San Nicolás"
    consulta: "Mirador de San Nicolás, Granada, España"
    dia: 1
    llegada: "13:45"

dias:
  - numero: 1
    titulo: "Alhambra y Albaicín"
    notas:
      - "Dejar la tarde libre para pasear por la Carrera del Darro."
    alojamiento:
      nombre: "Hotel Plaza Nueva"
      direccion: "Plaza Nueva, 2, Granada"

presupuesto:
  - { concepto: "Entradas Alhambra", importe: 19, categoria: "Entradas", por_persona: true }
  - { concepto: "Alojamiento", importe: 95, categoria: "Alojamiento" }
```

- `consulta` es lo que se busca en Nominatim; si no la indicas, se usa `nombre` + `zona`. También puedes dar `lat` y `lon` y evitar la geocodificación.
- El orden de visita dentro de cada día es el orden en que aparecen las paradas en la lista.
- Si no indicas `dias`, se crean automáticamente a partir del campo `dia` de las paradas; las fechas se calculan desde `fechas.inicio`.
- El ejemplo completo está en [`ejemplos/granada/viaje.yaml`](ejemplos/granada/viaje.yaml).

La referencia completa de campos, assets, comandos, recetas y variables de entorno está en **[`docs/guia-viaje.md`](docs/guia-viaje.md)**. El JSON Schema se consulta con `viaje esquema`.

## Cómo lo usa la IA para maquetar el PDF

1. **Planifica:** el agente diseña el viaje y escribe `viajes/<slug>/viaje.yaml` según el esquema.
2. **Prepara y genera assets:** elige las variantes según el diseño que tenga en mente (por ejemplo, `--extras rutas,capas` para tener mapas base y rutas transparentes; `--etiquetas nombres` para portadas; `--estilo gris` para un aire editorial; `--limpiar` si regenera en la misma carpeta).
   ```powershell
   viaje preparar viajes/<slug>/viaje.yaml --json
   viaje assets viajes/<slug>/viaje.yaml --salida-dir viajes/<slug>/assets --mapas viaje,dias --formatos png,svg --extras rutas,capas --json
   ```
3. **Lee el kit:** `assets.json` le dice qué mapas, capas base y rutas hay, con sus dimensiones y la proyección de cada parada; `datos.json` tiene todo el contenido, totales, colores y enlaces; `ruta.geojson` queda para lo que necesite geometría.
4. **Maqueta el PDF a su manera:** HTML/CSS + motor de impresión, LaTeX, InDesign, etc. Por ejemplo, en HTML:
   ```html
   <img src="assets/mapas/mapa-viaje.png" alt="Mapa general del viaje">
   <!-- o el SVG autocontenido: -->
   <img src="assets/mapas/mapa-viaje.svg" alt="Mapa general del viaje">
   <!-- ruta transparente sobre un fondo propio: -->
   <img src="assets/rutas/ruta-viaje.svg" alt="Ruta del viaje">
   <!-- capa base + etiquetas propias colocadas con proyeccion.paradas: -->
   <img src="assets/mapas/mapa-viaje-base.png" alt="Mapa base del viaje">
   ```
   Los nombres de parada, sus colores, distancias, duraciones y enlaces salen de `datos.json`. Los mapas no llevan títulos ni marcos: eso lo pone la maquetación.
5. **Revisa y entrega:** el agente comprueba que los assets existen, que no hay avisos raros y que el PDF final incluye la atribución de OpenStreetMap (también si usa las rutas transparentes).

En OpenCode, la skill [`.opencode/skills/planificar-viajes/SKILL.md`](.opencode/skills/planificar-viajes/SKILL.md) y [`AGENTS.md`](AGENTS.md) explican este flujo al agente. Ejemplo de petición:

> «Planea un viaje de 3 días en Granada para dos personas, a pie, y maquétame un PDF bonito con mapa general, un mapa por día, itinerario, fichas y presupuesto. Genérame antes los assets que necesites.»

El agente decidirá el plan, generará los assets con `viaje assets` y montará el PDF con su propio criterio.

## Comandos

| Comando | Para qué sirve |
| --- | --- |
| `viaje nuevo <carpeta>` | Crea una carpeta con una plantilla `viaje.yaml` válida (paradas de ejemplo en Granada). Opciones: `--titulo`, `--perfil`, `--forzar`, `--json`. |
| `viaje validar <yaml>` | Valida el esquema y la coherencia del viaje. |
| `viaje preparar <yaml>` | Geocodifica, calcula rutas y guarda `.viaje/estado.json`. Opciones: `--forzar`, `--sin-red`, `--json`. |
| `viaje assets <yaml>` | Genera el kit completo. Opciones: `--salida-dir`, `--mapas viaje,dias,paradas\|todos\|ninguno`, `--formatos png,svg\|ambos`, `--extras rutas,capas\|todos\|ninguno`, `--etiquetas numeros\|nombres\|ninguna`, `--estilo color\|gris`, `--limpiar`, `--ancho`, `--alto`, `--sin-red`, `--json`. |
| `viaje mapa <yaml>` | Genera un único mapa PNG o SVG. Opciones: `--ambito viaje\|dia:N\|parada:ID`, `--salida`, `--formato png\|svg`, `--capa completa\|base`, `--etiquetas numeros\|nombres\|ninguna`, `--estilo color\|gris`, `--ancho`, `--alto`, `--sin-red`, `--json`. |
| `viaje esquema` | Imprime el JSON Schema del archivo de viaje. |
| `viaje ejemplo` | Imprime un viaje YAML de ejemplo. |

Códigos de salida: `0` éxito, `2` error de uso o validación, `3` fallo de servicio externo, `1` error inesperado. Con `--json`, los errores también se devuelven como JSON con `ok: false`, `mensaje` y `errores`.

## Mapas y rutas

- **Teselas:** servidor estándar de OpenStreetMap (`tile.openstreetmap.org`), con caché local de 30 días y como máximo dos descargas simultáneas. Si no se pueden obtener todas las teselas, el mapa se dibuja en modo esquemático para que el asset nunca falte.
- **Mapas PNG:** resolución y proporción libres (`--ancho`, `--alto`; por defecto 2000 × 1250). Se pueden incrustar en cualquier maquetación.
- **Mapas SVG:** mismas teselas incrustadas como `data:` URI y capa de ruta, marcadores, escala y atribución en vectores. El archivo es autocontenido (no enlaza servidores externos) y se puede abrir en el navegador, incrustar en HTML o importar en herramientas de diseño.
- **Sin títulos ni marcos:** los mapas solo contienen cartografía, ruta, paradas, escala, norte y atribución. La composición (portada, marcos, recortes, títulos) es cosa de la maquetación.
- **Capas:** `completa` (por defecto) dibuja ruta y paradas; `base` (`--extras capas` o `viaje mapa --capa base`) deja solo la cartografía con escala, norte y atribución. El manifiesto incluye `proyeccion.paradas` con la posición `(x, y)` de cada parada sobre el mapa para colocar encima etiquetas o chinchetas propias.
- **Etiquetas:** `numeros` (por defecto) muestra el número en el marcador; `nombres` añade una etiqueta con el nombre junto al marcador; `ninguna` deja marcadores de color sin texto. El nombre se recorta a 26 caracteres.
- **Estilo:** `color` (por defecto) o `gris`: desatura las teselas y usa una paleta de tonos tinta en mapas, rutas, `datos.json` y el manifiesto.
- **Rutas transparentes:** con `--extras rutas` se generan SVG sin fondo, teselas, escala ni norte, solo con la ruta y los marcadores (con el mismo estilo y etiquetas elegidos). Llevan la atribución en `data-atribucion` y en `<desc>`; el PDF final debe mostrar «© OpenStreetMap contributors».
- **Numeración global:** las paradas conservan su número (1..N) en el mapa general, en los mapas de día y en los de parada, para que las leyendas y fichas coincidan.
- **Colores por día:** el mapa general y los mapas de día comparten la paleta de `datos.json` (`colores.por_dia`). En viajes de un día se usa el color de acento.
- **Limpieza:** `--limpiar` elimina los mapas y rutas del manifiesto anterior que ya no formen parte del kit nuevo. Solo actúa dentro de `mapas/` y `rutas/` de la carpeta de salida; nunca borra `datos.json`, `ruta.geojson` ni archivos ajenos o fuera de esas carpetas.
- **Geocodificación:** Nominatim, con caché de 90 días y una espera mínima de 1,1 s entre peticiones. Si un lugar no se encuentra, la herramienta sugiere afinar la consulta o usar `lat`/`lon`.
- **Rutas:** OSRM. Valores por defecto:
  - coche: `router.project-osrm.org`
  - a pie: `routing.openstreetmap.de/routed-foot`
  - bici: `routing.openstreetmap.de/routed-bike`

  Las URLs se pueden cambiar con variables de entorno. Si un tramo falla, se marca como «sin ruta», se dibuja como línea recta discontinua en los mapas y se avisa en el manifiesto; los totales solo suman los tramos calculados.
- **Caché:** por defecto en `~/.cache/viaje` (configurable con `VIAJE_CACHE_DIR`). El estado derivado del viaje se guarda en `.viaje/estado.json` junto al YAML y se reutiliza mientras el archivo no cambie.

Los servicios públicos de OpenStreetMap, Nominatim y OSRM son gratuitos y sin garantía de disponibilidad. Esta herramienta hace un uso personal y respetuoso; para un uso intensivo, configura servidores propios o de pago con las variables de entorno.

## Configuración

| Variable | Uso |
| --- | --- |
| `VIAJE_CACHE_DIR` | Carpeta de caché (por defecto `~/.cache/viaje`). |
| `VIAJE_USER_AGENT` | User-Agent para las peticiones HTTP. Conviene personalizarlo con un contacto si vas a usar los servicios públicos desde otros entornos. |
| `VIAJE_TILE_URL` | Plantilla de teselas, por defecto `https://tile.openstreetmap.org/{z}/{x}/{y}.png`. |
| `VIAJE_NOMINATIM_URL` | URL base de Nominatim. |
| `VIAJE_OSRM_COCHE`, `VIAJE_OSRM_PIE`, `VIAJE_OSRM_BICI` | URLs base de los servidores de rutas. |

En [`docs/guia-viaje.md`](docs/guia-viaje.md) están todas las variables, incluidas las de tiempos de espera y la fuente tipográfica de los mapas PNG.

## Estructura del proyecto

```text
viaje-cli/
├── src/viaje/
│   ├── cli.py            # comandos y salida JSON
│   ├── modelo.py         # modelo y validación del YAML
│   ├── red.py            # HTTP, caché, límites de peticiones
│   ├── lugares.py        # geocodificación (Nominatim)
│   ├── rutas.py          # cálculo de rutas (OSRM)
│   ├── preparar.py       # estado derivado .viaje/estado.json
│   ├── mapas.py          # mapas PNG y SVG con teselas, ruta y marcadores
│   ├── activos.py        # kit de assets: datos.json, ruta.geojson, assets.json
│   └── datos/            # esquema y plantilla YAML
├── ejemplos/granada/     # viaje YAML de ejemplo
├── docs/                 # guía, kit de assets de ejemplo
├── pruebas/              # pytest con red simulada
├── AGENTS.md             # instrucciones para agentes de IA
├── .opencode/skills/     # skill «planificar-viajes» para OpenCode
└── .github/workflows/    # integración continua
```

## Pruebas

```powershell
python -m pytest -q
```

Las pruebas no necesitan internet: simulan Nominatim, OSRM y las teselas. Comprueban la validación del YAML, la geocodificación y rutas con caché, los mapas PNG y SVG (teselas, modo esquemático, colores, numeración, XML válido), el kit de assets completo y los comandos de la CLI.

## Limitaciones conocidas

- La herramienta **no genera el PDF ni decide la maquetación**: eso es responsabilidad de la IA o de quien diseñe el documento.
- El transporte público no se enruta automáticamente (OSRM calcula rutas a pie, en bici o en coche). Puedes documentar horarios y alternativas en las notas.
- Las distancias y duraciones son estimaciones del motor de rutas; los horarios, precios y días de apertura no se verifican solos. La IA puede consultarlos en la web e indicar la fecha de consulta.
- Las rutas que cruzan la línea internacional de cambio de fecha o que dan la vuelta al mundo no están soportadas; para viajes muy largos el mapa general puede quedar a poca resolución.
- Con `--etiquetas nombres`, las etiquetas se colocan junto a su marcador; en zonas muy densas pueden solaparse entre sí o con la escala. En esos casos usa `numeros` y una leyenda propia, o genera un mapa con más tamaño.
- Sin conexión solo se puede usar lo que ya esté en la caché de geocodificación, rutas y teselas; en ese caso los mapas sin teselas se dibujan en modo esquemático.
- Los datos de mapas son © colaboradores de OpenStreetMap (ODbL). Si publicas un PDF o un asset generado, conserva la atribución que aparece en los mapas y en `assets.json`.

## Licencia

Código bajo licencia [MIT](LICENSE). Los datos de mapas y rutas pertenecen a sus respectivos proyectos: © colaboradores de OpenStreetMap, datos disponibles bajo ODbL.
