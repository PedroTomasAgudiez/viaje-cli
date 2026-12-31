# Guía de viaje-cli: datos, assets y comandos

`viaje-cli` convierte un archivo `viaje.yaml` en **assets** para que una IA o una persona maquete un PDF de viaje: mapas PNG/SVG, `datos.json`, `ruta.geojson` y un manifiesto `assets.json`.

La herramienta **no planifica el viaje ni maqueta el PDF**. El plan lo escribe quien use la herramienta (normalmente un agente de IA) en el YAML, y la composición del PDF (portada, secciones, tipografía, tablas, dónde va cada mapa…) se hace fuera, con HTML/CSS, LaTeX, InDesign o el sistema que se prefiera.

El JSON Schema del YAML está en [`src/viaje/datos/esquema-viaje.json`](../src/viaje/datos/esquema-viaje.json) y se imprime con `viaje esquema`. La validación real añade comprobaciones que el esquema no cubre: ids únicos, días repetidos, fechas dentro del rango y referencias entre paradas y días.

## 1. El archivo `viaje.yaml`

```yaml
version: 1
titulo: "Granada en 2 días"       # obligatorio
subtitulo: "Dos días a pie"       # opcional
descripcion: "..."                # opcional
zona: "Granada, España"           # contexto para geocodificar nombres sin consulta
fechas: { inicio: 2027-04-10, fin: 2027-04-11 }
perfil: a_pie                     # coche | a_pie | bici (por defecto: coche)
viajeros: 2                       # por defecto: 1
moneda: EUR                       # código de 3 letras; por defecto: EUR
paradas: [ ... ]                  # obligatorio, al menos una
dias: [ ... ]                     # opcional; se crea lo que falte
presupuesto: [ ... ]              # opcional
notas: [ ... ]                    # opcional (texto o lista)
checklist: [ ... ]                # opcional (texto o lista)
```

No hay sección `pdf` ni campos de maquetación: si aparecen, la validación los rechaza como campos desconocidos. Tampoco se permiten campos desconocidos en ningún otro nivel (`paradas[0].color`, `pdf`, `presupuestos`… se detectan y se señalan con su ruta).

### 1.1 Perfil de transporte

| Valor canónico | Alias aceptados | Ruta usada |
| --- | --- | --- |
| `coche` | `auto`, `car`, `driving` | Coche |
| `a_pie` | `a pie`, `pie`, `caminando`, `walking`, `foot` | A pie |
| `bici` | `bicicleta`, `bike`, `cycling` | Bicicleta |

### 1.2 Fechas y días

- Si indicas `fechas`, debes dar `inicio` y `fin` en formato `AAAA-MM-DD` y `inicio <= fin`.
- Cada día admite `numero`, `titulo`, `fecha`, `notas` y `alojamiento`.
- Si un día no tiene `fecha` y el viaje tiene `fechas.inicio`, se calcula como `inicio + (numero - 1) días`. Si esa fecha o una explícita queda fuera de `[inicio, fin]`, se produce un error de validación.
- Si no indicas `dias`, se crean automáticamente para todos los números de día usados por las paradas.
- Si indicas `dias` pero una parada usa un día que no está en la lista, ese día se crea automáticamente y se emite un aviso.
- Los números de día no tienen por qué ser consecutivos; si no lo son, se emite un aviso. Un día sin paradas, sin notas y sin alojamiento también genera un aviso.
- `alojamiento` puede ser un texto o un objeto `{ nombre, direccion, notas }`; `nombre` es obligatorio en el objeto.

### 1.3 Paradas

| Campo | Tipo | Notas |
| --- | --- | --- |
| `id` | texto | Único; solo minúsculas, números, `-` y `_`. Si falta, se genera `parada-1`, `parada-2`… sin chocar con ids existentes. |
| `nombre` | texto | Obligatorio. |
| `consulta` | texto | Consulta para Nominatim. Si falta y no hay coordenadas, se usa `nombre` + `zona` (si `zona` no está ya contenida en el nombre). |
| `direccion` | texto | Dirección corta para mostrar. **No se usa para geocodificar.** Si se omite y la parada se geocodifica, `datos.json` incluye la dirección de Nominatim en `direccion_geocodificada` y la usa como `direccion`. |
| `lat`, `lon` | números | Deben indicarse juntos; evitan la geocodificación. `lat` entre -90 y 90; `lon` entre -180 y 180. |
| `dia` | entero ≥ 1 | Por defecto 1. El orden de visita dentro del día es el orden de la lista `paradas`. |
| `llegada`, `salida` | texto `HH:MM` | Entre comillas en YAML. Se normalizan a dos dígitos de hora (`9:05` → `09:05`). Un número como `900` es un error. |
| `notas` | texto o lista | Cada línea no vacía se convierte en un elemento; se elimina un prefijo `- `, `* ` o `• `. |
| `como_llegar` | texto | Se exporta en `datos.json`. |
| `web` | texto | Si empieza por `www.` se le añade `https://`. |
| `coste` | número ≥ 0 | Coste orientativo de la visita. Es informativo: no se suma automáticamente al presupuesto. |
| `categoria` | texto | Etiqueta breve: `Monumento`, `Museo`, `Mirador`, `Restaurante`… |

Precedencia para localizar una parada:

1. `lat` y `lon` si están presentes (no se llama a Nominatim).
2. `consulta` si está presente.
3. `nombre`, añadiendo `, zona` si el viaje define `zona` y no aparece ya en el nombre.

Las coordenadas del estado se redondean a 6 decimales. Para zonas rurales o nombres ambiguos conviene escribir una `consulta` precisa, por ejemplo `"Mirador de San Nicolás, Granada, España"`.

### 1.4 Presupuesto

Cada gasto admite `concepto` (obligatorio), `importe` (obligatorio, número), `categoria` (por defecto `General`), `nota` y `por_persona` (booleano, por defecto `false`).

Si `por_persona: true`, el importe se multiplica por `viajeros` para calcular `importe_total`, los totales por categoría y el total general. Todo ello se exporta ya calculado en `datos.json`, pero la herramienta no dibuja ninguna tabla.

### 1.5 Notas y checklist

`notas` y `checklist` aceptan una cadena o una lista de cadenas. Las cadenas se dividen por líneas; las líneas vacías se ignoran y se quita un prefijo de viñeta (`- `, `* `, `• `). Se exportan como listas en `datos.json`.

## 2. El kit de assets

Con `viaje assets viaje.yaml --salida-dir <carpeta>` se genera:

```text
<carpeta>/
├── assets.json          # manifiesto
├── datos.json           # datos del viaje, totales, colores y enlaces
├── ruta.geojson         # geometrías para GIS o gráficos propios
├── mapas/               # solo si se piden mapas
│   ├── mapa-viaje.png
│   ├── mapa-viaje.svg
│   ├── mapa-viaje-base.png        # con --extras capas
│   ├── mapa-viaje-base.svg        # con --extras capas
│   ├── mapa-dia-1.png
│   ├── mapa-dia-1.svg
│   ├── mapa-dia-2.png
│   ├── mapa-dia-2.svg
│   ├── mapa-parada-<id>.png       # con --mapas paradas
│   └── mapa-parada-<id>.svg
└── rutas/               # con --extras rutas
    ├── ruta-viaje.svg
    ├── ruta-dia-1.svg
    └── ruta-dia-2.svg
```

Los archivos se sobrescriben al regenerar en la misma carpeta. Por defecto la herramienta **no borra** archivos antiguos que no formen parte de la nueva lista; para cambiarte de formatos o ámbitos usa una carpeta limpia o añade `--limpiar`, que elimina los mapas y rutas del manifiesto anterior que ya no estén en el kit nuevo. La limpieza solo actúa dentro de `mapas/` y `rutas/` de la carpeta de salida: ignora rutas absolutas, `..`, otras carpetas y los archivos de datos (`datos.json`, `ruta.geojson`), que siempre se sobrescriben. El manifiesto siempre refleja los assets de la última generación.

### 2.1 `assets.json` (manifiesto)

```json
{
  "version": 1,
  "generado": "2027-01-15T10:00:00+00:00",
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
      "nombre": "mapa-viaje",
      "capa": "completa",
      "ancho": 2000,
      "alto": 1250,
      "modo": "teselas",
      "zoom": 15,
      "proyeccion": {
        "zoom": 15,
        "escala": 1.0,
        "paradas": [
          {"id": "alhambra", "indice": 1, "x": 1319.4, "y": 638.2},
          {"id": "mirador-san-nicolas", "indice": 2, "x": 1180.1, "y": 431.7}
        ]
      },
      "paradas": ["alhambra", "mirador-san-nicolas", "catedral"],
      "tramos": 2,
      "avisos": []
    },
    {
      "archivo": "mapas/mapa-viaje-base.png",
      "formato": "png",
      "ambito": "viaje",
      "nombre": "mapa-viaje-base",
      "capa": "base",
      "ancho": 2000,
      "alto": 1250,
      "modo": "teselas",
      "zoom": 15,
      "proyeccion": {"zoom": 15, "escala": 1.0, "paradas": ["..."]},
      "paradas": ["alhambra", "mirador-san-nicolas", "catedral"],
      "tramos": 0,
      "avisos": []
    }
  ],
  "rutas": [
    {
      "archivo": "rutas/ruta-viaje.svg",
      "formato": "svg",
      "tipo": "ruta",
      "ambito": "viaje",
      "nombre": "ruta-viaje",
      "ancho": 2000,
      "alto": 1250,
      "proyeccion": {"zoom": 15, "escala": 1.0, "paradas": ["..."]},
      "paradas": ["alhambra", "mirador-san-nicolas", "catedral"],
      "tramos": 2,
      "avisos": []
    }
  ],
  "colores": {
    "acento": "#D9480F",
    "tinta": "#14213D",
    "paleta": ["#D9480F", "#1971C2", "#2B8A3E"],
    "por_dia": {"1": "#D9480F", "2": "#1971C2"}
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

- `mapas[].archivo` es una ruta relativa a la carpeta del kit.
- `mapas[].modo` es `teselas` o `esquematico`.
- `mapas[].ambito` es `viaje`, `dia:N` o `parada:ID`.
- `mapas[].capa` es `completa` (ruta + paradas) o `base` (sin ruta ni paradas; solo se genera con `--extras capas`).
- `mapas[].paradas` lista los ids incluidos, en orden; `mapas[].tramos` es el número de tramos dibujados (0 en capas base).
- `proyeccion` contiene `zoom`, `escala` y `paradas`: la posición `(x, y)` en píxeles de cada parada sobre ese mapa concreto (mismo sistema que el PNG y que el `viewBox` del SVG). Sirve para superponer etiquetas, chinchetas o llamadas propias sobre una capa base.
- `rutas[]` describe los SVG transparentes generados con `--extras rutas` (misma estructura que un mapa, con `tipo: "ruta"`).
- `extras` indica los extras activados; `estilo` y `etiquetas` recogen las opciones usadas.
- `avisos` recoge avisos de mapas (teselas que fallaron, días sin paradas, capas base sin mapas, manifiesto anterior ilegible…), deduplicados.
- `colores.por_dia` usa los números de día como claves de texto (JSON).

### 2.2 `datos.json`

Incluye todo lo que la maquetación suele necesitar, ya resuelto y calculado:

| Clave | Contenido |
| --- | --- |
| `version`, `generado` | Versión del formato y marca de tiempo UTC. |
| `estilo` | Estilo con el que se generó el kit (`color` o `gris`); afecta a `colores` y a los colores de días, paradas y tramos. |
| `titulo`, `subtitulo`, `descripcion`, `zona` | Campos del YAML. |
| `fechas` | `{inicio, fin}` en ISO o `null`. |
| `perfil`, `perfil_etiqueta` | Código (`a_pie`) y etiqueta legible (`A pie`). |
| `viajeros`, `moneda` | Del YAML. |
| `resumen` | Días, paradas, tramos, tramos calculados/sin ruta, distancia total (m), duración total (s), presupuesto total y por persona. |
| `colores` | Misma paleta que los mapas (`acento`, `tinta`, `paleta`, `por_dia`). |
| `dias[]` | `numero`, `titulo`, `fecha` (ISO o null), `color`, `paradas` (ids en orden), `distancia_m`, `duracion_s`, `alojamiento` (`{nombre, direccion, notas}` o null), `notas`. |
| `paradas[]` | `id`, `indice` (global 1..N), `nombre`, `dia`, `lat`, `lon`, `direccion`, `direccion_geocodificada`, `consulta`, `fuente`, `llegada`, `salida`, `horario`, `categoria`, `coste`, `web`, `como_llegar`, `notas`, `color`, `enlaces` (`osm`, `google_maps`). |
| `tramos[]` | `dia`, `desde`, `hasta`, `desde_indice`, `hasta_indice`, `desde_nombre`, `hasta_nombre`, `perfil`, `estado` (`ok` o `recto`), `distancia_m`, `duracion_s`, `aviso`, `fuente`, `puntos_geometria`, `enlaces` (`osm`, `google_maps`). La geometría completa está en `ruta.geojson`. |
| `presupuesto` | `gastos[]` (con `importe`, `importe_total`, `categoria`, `nota`, `por_persona`), `por_categoria`, `total`, `por_persona`. |
| `notas`, `checklist` | Listas del YAML. |
| `atribucion` | Textos de atribución y licencia. |

Los tramos con `estado: "recto"` son los que no se pudieron calcular: no suman en los totales, se dibujan como línea recta discontinua en los mapas y traen un `aviso` explicativo.

**Enlaces útiles:** cada parada incluye `enlaces.osm` (ficha del punto en OpenStreetMap) y `enlaces.google_maps` (búsqueda por coordenadas). Cada tramo incluye `enlaces.osm` (indicaciones en OpenStreetMap con el motor adecuado al perfil: `fossgis_osrm_foot`, `fossgis_osrm_bike` o `fossgis_osrm_car`) y `enlaces.google_maps` (con `travelmode=walking`, `bicycling` o `driving`). Son URLs listas para enlazar desde el PDF o convertir en códigos QR con la herramienta de maquetación.

### 2.3 `ruta.geojson`

`FeatureCollection` en WGS84 con coordenadas en orden `[lon, lat]`:

- Un `Feature` de tipo `Point` por parada, con propiedades `tipo: "parada"`, `id`, `indice`, `nombre`, `dia`, `categoria`, `llegada`, `salida`, `color`, `enlaces`.
- Un `Feature` de tipo `LineString` por tramo, con propiedades `tipo: "tramo"`, `dia`, `desde`, `hasta`, `desde_indice`, `hasta_indice`, `desde_nombre`, `hasta_nombre`, `perfil`, `estado`, `distancia_m`, `duracion_s`, `fuente`, `color`, `enlaces`.
- Un tramo de distancia cero se representa como `LineString` con el mismo punto repetido dos veces (GeoJSON válido).
- Incluye `atribucion` como miembro externo de la colección.

### 2.4 Mapas, capas base y rutas transparentes

- **Ámbitos:** `viaje` (todas las paradas y tramos), `dias` (un mapa por día con sus paradas y tramos) y `paradas` (un mapa por parada, sin tramos). Con `--mapas todos` se generan los tres; con `--mapas ninguno` no se genera ningún mapa.
- **Nombres:** `mapa-viaje`, `mapa-dia-N`, `mapa-parada-<id>` dentro de `mapas/`, con extensión `.png` y/o `.svg` según `--formatos`.
- **Capas:** con `--extras capas` se genera además una variante `*-base` por cada mapa y formato: mismo encuadre y teselas, pero sin ruta, marcadores ni etiquetas (sí conserva escala, norte y atribución). El campo `proyeccion.paradas` del manifiesto da la posición `(x, y)` de cada parada sobre ese mapa. La capa base y su mapa completo comparten `proyeccion`, así que puedes colocar etiquetas o chinchetas propias sobre la base con las mismas coordenadas que usa el mapa completo.
- **Rutas transparentes:** con `--extras rutas` se generan `rutas/ruta-viaje.svg` y `rutas/ruta-dia-N.svg`: solo ruta y marcadores (con el mismo estilo, colores y etiquetas elegidos), sin teselas, fondo, escala ni norte. Llevan la atribución en `data-atribucion` y en `<desc>`; el PDF final debe mostrar «© OpenStreetMap contributors».
- **Etiquetas:** `--etiquetas numeros` (por defecto) dibuja el número en el marcador; `nombres` añade una etiqueta con el nombre junto a cada marcador (el nombre se recorta a 26 caracteres); `ninguna` deja los marcadores como puntos de color sin texto.
- **Estilo:** `--estilo gris` desatura las teselas y usa una paleta de tonos tinta (`PALETA_GRIS`) en rutas, marcadores, `datos.json`, `ruta.geojson` y manifiesto. La barra de escala y la atribución también pasan a tinta neutra. En estilo `color` se usa la paleta habitual.
- **Dimensiones:** `--ancho` y `--alto` (por defecto 2000 × 1250, mínimo 320 × 240). Se aplican a todos los mapas, capas base y rutas del kit; para tamaños distintos por ámbito, usa `viaje mapa` varias veces.
- **Contenido:** teselas de OpenStreetMap (o fondo esquemático con rejilla si fallan), ruta con color por día, paradas, barra de escala, flecha de norte y atribución «© OpenStreetMap contributors». En modo esquemático la atribución dice «Esquemático · © OpenStreetMap contributors».
- **Sin texto de maquetación:** no hay títulos, subtítulos, pies, marcos ni numeración de página. Eso lo añade quien compone el PDF.
- **Numeración global:** una parada conserva su `indice` en el mapa general, en el de su día, en el suyo propio y en las rutas transparentes. Si el viaje tiene tres paradas y el día 2 empieza en la parada 3, su mapa de día mostrará «3» y «4», no «1» y «2».
- **Colores:** si el viaje tiene más de un día, cada día usa su color de la paleta y los marcadores de sus paradas usan el mismo color. En viajes de un día todo usa el color de acento. Las paletas son:
  - color: `#D9480F`, `#1971C2`, `#2B8A3E`, `#9C36B5`, `#C2255C`, `#0C8599`, `#5F3DC4`, `#A61E4D` (acento `#D9480F`).
  - gris: `#222222`, `#666666`, `#3A3A3A`, `#7A7A7A`, `#111111`, `#555555`, `#4A4A4A`, `#707070` (acento `#222222`; grises neutros, sin tinte de color).
- **PNG:** imagen RGB con texto rasterizado (marcadores, etiquetas, escala y atribución). Se puede usar en cualquier compositor.
- **SVG:** mismo encuadre y estilo; las teselas van incrustadas como `data:image/png;base64,...` en `xlink:href` (en gris se incrustan ya convertidas a escala de grises) y la ruta, marcadores, etiquetas, escala, norte y atribución son vectores. No contiene enlaces externos ni `id`s que colisionen al incrustar varios SVG en el mismo HTML. Es XML válido y autocontenido.
- **Teselas:** se leen de la caché o se descargan con un máximo de dos peticiones simultáneas; cada tesela se reintenta hasta tres veces. Si alguna falla, el mapa completo pasa a modo esquemático para no dejar huecos. Generar una capa base justo después de su mapa completo reutiliza las teselas de la caché.

## 3. Comandos

### `viaje nuevo <carpeta>`

Crea `<carpeta>/viaje.yaml` a partir de la plantilla incluida (un viaje de ejemplo por Granada, listo para validar y preparar).

- `--titulo "..."`: título del viaje (por defecto «Mi viaje de ejemplo»).
- `--perfil coche|a_pie|bici`: perfil del viaje (por defecto `a_pie`).
- `--forzar`: sobrescribe `viaje.yaml` si ya existe.
- `--json`: salida JSON.

### `viaje validar <yaml> [--json]`

Valida el YAML y muestra título, perfil, número de días y paradas y avisos. Código 0 si es válido; 2 si hay errores.

### `viaje preparar <yaml> [--forzar] [--sin-red] [--json]`

1. Valida el YAML.
2. Localiza las paradas sin coordenadas (Nominatim o caché).
3. Calcula los tramos entre paradas consecutivas de cada día (OSRM o caché).
4. Escribe `.viaje/estado.json` junto al YAML y devuelve un resumen.

Reutiliza el estado si la huella del YAML y el perfil no han cambiado. `--forzar` ignora el estado existente, aunque sigue usando la caché de red. `--sin-red` no hace peticiones externas: usa la caché para geocodificar y rutear, y marca como «recto» cualquier tramo sin ruta en caché.

Con `--json`, la salida incluye `reutilizado`, `resumen`, `paradas` (con latitud, longitud, dirección y fuente) y `tramos` sin geometría completa pero con `puntos_geometria`. El estado completo con las geometrías queda en `.viaje/estado.json`.

Si alguna parada no se puede localizar, se devuelven todos los fallos juntos en `errores` y el código de salida es 3; no se escribe estado.

### `viaje assets <yaml> [opciones]`

Genera el kit de assets y devuelve su manifiesto.

- `--salida-dir <carpeta>`: carpeta de salida; por defecto `<carpeta-del-yaml>/assets`.
- `--mapas viaje,dias,paradas`: lista separada por comas. Por defecto `viaje,dias`. Acepta `todos` (los tres ámbitos) y `ninguno` (solo datos, sin mapas). No se puede combinar `ninguno` con otros valores.
- `--formatos png,svg`: lista separada por comas; por defecto `png`. Acepta `ambos` como sinónimo de `png,svg`.
- `--extras rutas,capas`: extras separados por comas; por defecto `ninguno`. Acepta `todos` y `ninguno` (no se puede combinar `ninguno` con otros valores).
  - `rutas`: genera `rutas/ruta-viaje.svg` y `rutas/ruta-dia-N.svg` (SVG transparentes solo de ruta), independientemente de `--mapas`.
  - `capas`: genera una variante `*-base` por cada mapa seleccionado en `--mapas`, en los formatos de `--formatos`.
- `--etiquetas numeros|nombres|ninguna`: etiquetas de los marcadores en mapas y rutas (por defecto `numeros`). Las capas base no dibujan marcadores.
- `--estilo color|gris`: estilo de mapas, rutas, colores de `datos.json`/`ruta.geojson` y manifiesto (por defecto `color`).
- `--limpiar`: elimina los mapas y rutas del manifiesto anterior que no formen parte del kit nuevo. Solo borra rutas relativas seguras dentro de `mapas/` o `rutas/` de `--salida-dir`; nunca borra `datos.json`, `ruta.geojson`, archivos de otras carpetas ni directorios con contenido. Si el manifiesto anterior está corrupto, avisa y no limpia.
- `--ancho` / `--alto`: tamaño de mapas, capas base y rutas en píxeles; por defecto 2000 × 1250; mínimo 320 × 240.
- `--sin-red`: no hace peticiones externas; usa solo la caché de geocodificación, rutas y teselas.
- `--json`: salida JSON con `ok`, `salida_dir`, `manifiesto`, `datos`, `geojson`, `estilo`, `etiquetas`, `extras`, `mapas`, `rutas`, `colores`, `atribucion`, `eliminados` y `avisos`.

Antes de generar el kit se prepara el viaje si hace falta (o se reutiliza su estado). Si `--salida-dir` es un archivo existente o los argumentos no son válidos, se devuelve un error de uso (código 2) sin hacer peticiones de red. Si se usa `--extras capas` con `--mapas ninguno`, no se genera ninguna capa base y se añade un aviso.

### `viaje mapa <yaml> [opciones]`

Genera un único mapa, sin tocar el resto del kit.

- `--ambito viaje` (por defecto), `dia:N` o `parada:ID`. La numeración de paradas es siempre la global del viaje y los colores siguen la paleta de días del viaje.
- `--salida archivo.png|archivo.svg`: si se omite, se crea `mapa.*`, `mapa-dia-N.*` o `mapa-<id>.*` junto al YAML (con el sufijo `-base` si se usa `--capa base`).
- `--formato png|svg`: si se omite, se deduce de la extensión de `--salida` (`.png` o `.svg`) o se usa `png`. Si indicas `--formato` y `--salida` con extensión, deben coincidir.
- `--capa completa|base`: `completa` (por defecto) o `base` (sin ruta ni marcadores, con proyección de paradas en la salida).
- `--etiquetas numeros|nombres|ninguna`: etiquetas de los marcadores (por defecto `numeros`).
- `--estilo color|gris`: estilo del mapa (por defecto `color`).
- `--ancho` / `--alto`: por defecto 2000 × 1250; mínimo 320 × 240.
- `--sin-red`: solo caché de teselas.
- `--json`: metadatos del mapa (`formato`, `capa`, `etiquetas`, `estilo`, `modo`, `ancho`, `alto`, `zoom`, `escala`, `proyeccion`, `teselas`, `teselas_cache`, `teselas_descargadas`, `avisos`).

Un día sin paradas produce un error de uso en `viaje mapa --ambito dia:N`; en `viaje assets` simplemente se omite su mapa con un aviso.

### `viaje esquema` y `viaje ejemplo`

`esquema` imprime el JSON Schema; `ejemplo` imprime la plantilla YAML con el título «Granada en 2 días» y perfil `a_pie`.

### Códigos de salida

| Código | Significado |
| --- | --- |
| `0` | Éxito. |
| `2` | Error de uso (argumentos, ámbito, formato, día inexistente, carpeta de salida inválida) o de validación del YAML. |
| `3` | Fallo de un servicio externo necesario (geocodificación) o error de escritura. |
| `1` | Error inesperado. |
| `130` | Cancelación con Ctrl+C. |

Con `--json`, los errores controlados producen `{"ok": false, "mensaje": "...", "errores": [{"campo": "...", "mensaje": "..."}], "avisos": [...]}` por la salida estándar, además del código de salida.

## 4. Estado, caché y comportamiento sin conexión

- **Estado del viaje:** `.viaje/estado.json` en la misma carpeta que el YAML. Incluye huella SHA-256 del YAML, perfil, coordenadas resueltas, tramos con geometría, resumen y avisos. No lo edites a mano: se regenera solo cuando cambia el YAML o el perfil, o con `--forzar`.
- **Caché de red:** por defecto `~/.cache/viaje` (en Windows, `C:\Users\<usuario>\.cache\viaje`).
  - `geocodificacion/`: resultados de Nominatim, 90 días.
  - `rutas/`: rutas de OSRM, 30 días; la clave incluye perfil y URL del servidor.
  - `teselas/<hash-url>/<z>/<x>/<y>.png`: teselas, 30 días.
  - `turnos/`: marcas de tiempo para respetar la espera entre peticiones a Nominatim.
- **Reintentos de teselas:** cada tesela se intenta hasta 3 veces con esperas crecientes; si aun así falla alguna, el mapa completo se sustituye por el esquema vectorial para no dejar huecos.
- **Sin conexión (`--sin-red`):** nunca se abre una conexión. Si falta un lugar en la caché de geocodificación, el comando falla con código 3; si falta una ruta, el tramo queda como «recto» con aviso; si faltan teselas, el mapa es esquemático. Los assets ya generados en disco no necesitan red para usarse.

## 5. Variables de entorno

| Variable | Valor por defecto | Descripción |
| --- | --- | --- |
| `VIAJE_CACHE_DIR` | `~/.cache/viaje` | Carpeta raíz de la caché. |
| `VIAJE_USER_AGENT` | `viaje-cli/0.3.0 (+https://github.com/PedroTomasAgudiez/viaje-cli)` | User-Agent HTTP. Personalízalo con tu contacto si haces un uso intensivo. |
| `VIAJE_TILE_URL` | `https://tile.openstreetmap.org/{z}/{x}/{y}.png` | Plantilla de teselas. Debe contener `{z}`, `{x}` e `{y}`. |
| `VIAJE_NOMINATIM_URL` | `https://nominatim.openstreetmap.org` | URL base de Nominatim. |
| `VIAJE_OSRM_COCHE` | `https://router.project-osrm.org` | URL base de OSRM para coche. |
| `VIAJE_OSRM_PIE` | `https://routing.openstreetmap.de/routed-foot` | URL base para rutas a pie. |
| `VIAJE_OSRM_BICI` | `https://routing.openstreetmap.de/routed-bike` | URL base para rutas en bicicleta. |
| `VIAJE_TIMEOUT` | `20` | Tiempo máximo de cada petición HTTP, en segundos. |
| `VIAJE_ESPERA_NOMINATIM` | `1.1` | Espera mínima entre peticiones a Nominatim, en segundos. |
| `VIAJE_ESPERA_OSRM` | `0.25` | Espera mínima entre peticiones a OSRM. |
| `VIAJE_ESPERA_TESELAS` | `0.12` | Espera mínima entre peticiones de teselas. |
| `VIAJE_ESPERA_REINTENTO_TESELA` | `0.6` | Espera base antes de reintentar una tesela (la segunda espera es 2,2 veces mayor). |
| `VIAJE_FUENTE`, `VIAJE_FUENTE_NEGRITA` | autodetección | Rutas a fuentes TTF/OTF para las etiquetas, la escala y la atribución de los mapas PNG. Los SVG usan una pila de fuentes del sistema. |
| `VIAJE_DEBUG` | desactivado | Si vale `1`, muestra la traza completa ante errores inesperados. |

Las URLs de OSRM deben apuntar a servidores compatibles con la API de OSRM y usar `/route/v1/driving/...`; los servidores públicos de `routing.openstreetmap.de` emplean esa ruta tanto para a pie como para bicicleta. `VIAJE_OSRM_A_PIE` se acepta como alias de `VIAJE_OSRM_PIE`.

## 6. Recetas

**Kit completo con mapas por día y por parada, capas base y rutas transparentes:**

```powershell
viaje assets viaje.yaml --salida-dir assets/viaje --mapas todos --formatos ambos --extras todos --ancho 2000 --alto 1250
```

**Solo datos (para que la IA use su propia cartografía o mapas ya existentes):**

```powershell
viaje assets viaje.yaml --salida-dir assets/viaje --mapas ninguno
```

**Solo rutas transparentes, sin mapas con teselas:**

```powershell
viaje assets viaje.yaml --salida-dir assets/viaje --mapas ninguno --extras rutas
```

**Mapas panorámicos para cabeceras de día, con nombres y estilo gris:**

```powershell
viaje assets viaje.yaml --salida-dir assets/viaje --mapas viaje,dias --ancho 2400 --alto 900 --formatos png,svg --etiquetas nombres --estilo gris
```

**Regenerar en la misma carpeta y limpiar lo que ya no pertenece al kit:**

```powershell
viaje assets viaje.yaml --salida-dir assets/viaje --mapas viaje,dias --formatos png --extras capas --limpiar
```

**Un mapa SVG de un día concreto, cuadrado para redes o para una ficha:**

```powershell
viaje mapa viaje.yaml --ambito dia:2 --salida dia-2.svg --ancho 1600 --alto 1600
```

**Una capa base para superponer etiquetas propias:**

```powershell
viaje mapa viaje.yaml --salida mapa-base.png --capa base --ancho 2000 --alto 1250 --json
```

**Viaje con coordenadas manuales (sin geocodificación):**

```yaml
paradas:
  - id: inicio
    nombre: "Punto de inicio"
    lat: 37.176055
    lon: -3.588110
    direccion: "Calle Real de la Alhambra, s/n"
```

**Incrustar los assets en una maquetación HTML (la hace la IA o tú, no la herramienta):**

```html
<figure class="mapa-portada">
  <img src="assets/mapas/mapa-viaje.svg" alt="Mapa general del viaje">
  <figcaption>Ruta completa · © OpenStreetMap contributors</figcaption>
</figure>

<section style="--color-dia: #1971C2">
  <h2>Día 2 · San Jerónimo y Parque de las Ciencias</h2>
  <img src="assets/mapas/mapa-dia-2.png" alt="Mapa del día 2">
</section>

<!-- Ruta transparente sobre un fondo propio (portada o separador) -->
<div class="portada">
  <img class="ruta-decorativa" src="assets/rutas/ruta-viaje.svg" alt="">
</div>

<!-- Capa base + etiquetas propias colocadas con assets.json -> mapas[capa=base].proyeccion.paradas -->
<figure class="mapa-con-overlays" style="position: relative">
  <img src="assets/mapas/mapa-viaje-base.png" alt="Mapa base del viaje">
  <!-- Ejemplo: para una parada con x=1319.4, y=638.2 en un mapa de 2000×1250,
       posiciona tu etiqueta con left: 65.97%; top: 51.06% -->
</figure>
```

Los valores de `--color-dia`, los títulos de día, las paradas, distancias, duraciones y enlaces están en `datos.json`; los colores coinciden con los de los mapas. Las rutas transparentes no llevan atribución visible: incluye «© OpenStreetMap contributors» en el PDF cuando las uses.

## 7. Flujo de trabajo con IA

La herramienta no llama a ningún modelo. Un agente (por ejemplo, OpenCode) hace la planificación y la maquetación, y usa la CLI para lo geográfico:

1. **Entender la petición:** destino, días o fechas, viajeros, medio de transporte, ritmo, presupuesto y tipo de documento que quiere el usuario.
2. **Planificar:** el agente elige paradas, las agrupa por día con lógica geográfica, asigna horarios realistas, añade notas, presupuesto y checklist, y escribe `viajes/<slug>/viaje.yaml`.
3. **Preparar y generar assets:**
   - `viaje validar viajes/<slug>/viaje.yaml --json`
   - `viaje preparar viajes/<slug>/viaje.yaml --json`
   - `viaje assets viajes/<slug>/viaje.yaml --salida-dir viajes/<slug>/assets --mapas viaje,dias --formatos png,svg --extras rutas,capas --json`
   El agente elige `--extras`, `--etiquetas` y `--estilo` según el diseño; si regenera en la misma carpeta, añade `--limpiar`.
4. **Revisar:** corregir errores de validación, mirar avisos (días sin paradas, tramos sin ruta, mapas esquemáticos), comprobar que las distancias por día son razonables y que los assets están en disco.
5. **Maquetar el PDF:** el agente decide la estructura visual, elige qué assets incrustar (mapas completos, capas base con etiquetas propias, rutas transparentes, fichas…), toma textos, cifras, colores, proyección y enlaces de `assets.json`/`datos.json`, y genera el PDF con su propio sistema (HTML/CSS + impresión, LaTeX, etc.). La herramienta no interviene en este paso.
6. **Entregar:** PDF final, carpeta de assets, resumen breve y salvedades (horarios o precios no verificados, tramos sin ruta, mapas esquemáticos).

Buenas prácticas al preparar el YAML:

- No inventes coordenadas si puedes usar una `consulta` precisa; si usas coordenadas, que sean reales.
- No planifiques visitas en días de cierre conocidos sin advertirlo.
- Deja tiempo para desplazamientos, comidas y descansos; los tiempos de ruta no incluyen visitas.
- Ajusta el presupuesto a la moneda y al número de viajeros; usa `por_persona: true` cuando corresponda.
- Conserva la atribución de OpenStreetMap en el PDF final y en cualquier asset que publiques.

## 8. Limitaciones

- La herramienta **no genera el PDF ni decide la maquetación**; solo produce assets y datos.
- Sin enrutado de transporte público; se pueden documentar alternativas en las notas.
- Los servicios públicos de OSM/Nominatim/OSRM pueden limitar o denegar peticiones temporalmente; la caché y los reintentos mitigan el problema, y las URLs son configurables.
- Los tiempos de OSRM son estimaciones sin tráfico en tiempo real ni horarios de apertura.
- Los mapas estáticos usan la proyección Web Mercator; viajes que cruzan la línea de cambio de fecha (±180° de longitud) no están soportados y los viajes intercontinentales pueden quedar con poca resolución.
- Los SVG incrustan las teselas como PNG en base64: la capa de ruta, los marcadores y los rótulos son vectoriales, pero el mapa base tiene la resolución de las teselas descargadas.
- En los mapas PNG, la tipografía de escalas, etiquetas y atribución depende de las fuentes del sistema o de `VIAJE_FUENTE` / `VIAJE_FUENTE_NEGRITA`; si no se encuentra ninguna, se usa la fuente por defecto de Pillow. Los SVG usan una pila de fuentes del sistema (`Segoe UI`, `Arial`, `Helvetica`).
- Con `--etiquetas nombres`, las etiquetas se colocan a izquierda o derecha del marcador según el espacio disponible; en zonas muy densas pueden solaparse entre sí o con la escala. Los nombres se recortan a 26 caracteres. En SVG el ancho de la caja de texto es una estimación, por lo que puede quedar algo más holgada o ajustada que en PNG.
- Las rutas transparentes no llevan atribución visible (solo en `data-atribucion` y `<desc>`): es responsabilidad de la maquetación mostrar «© OpenStreetMap contributors» en el PDF final.
- `--limpiar` solo elimina mapas/rutas nombrados en el manifiesto anterior cuya ruta relativa segura cae dentro de `mapas/` o `rutas/`. Si el manifiesto se editó a mano con rutas externas, `..` u otras carpetas, esas entradas se ignoran.
