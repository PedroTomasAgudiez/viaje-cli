---
name: planificar-viajes
description: Planifica viajes y maqueta PDFs de viaje usando la CLI local viaje-cli (comando `viaje`) para generar los assets (mapas PNG/SVG, datos.json, ruta.geojson, assets.json). Úsala cuando el usuario pida planear o diseñar un viaje, crear un itinerario, un mapa de ruta, fichas de lugares, un presupuesto de viaje o un PDF de viaje.
---

# Planificar viajes y maquetar el PDF con assets de viaje-cli

Tú haces dos cosas: **planificar el viaje** y **maquetar el PDF**. La CLI local `viaje` hace una sola cosa: convertir tu plan en **assets** (mapas, datos y rutas) que después usas en la maquetación. La CLI no genera el PDF ni decide el diseño.

## Antes de empezar

1. Lee `docs/guia-viaje.md` (referencia del YAML, del kit de assets y de los comandos) y, si tienes dudas del formato, ejecuta `viaje esquema`.
2. Comprueba cómo invocar la CLI:
   - Si existe `.venv`, usa `.venv\Scripts\python.exe -m viaje` (Windows) o `.venv/bin/python -m viaje`.
   - Si `viaje` está instalado, úsalo directamente.
   - Como alternativa sin instalar: en PowerShell, `$env:PYTHONPATH = "src"; python -m viaje ...`.

## 1. Entender y completar la petición

Datos imprescindibles: destino(s), duración o fechas, número de viajeros, medio de transporte (coche, a pie o bici), ritmo, presupuesto aproximado y qué documento quiere (PDF completo, solo mapa, itinerario, fichas…).

- Si faltan datos que cambian mucho el plan (ciudad de origen, fechas, viaja con niños…), pregunta de forma breve; no hagas un interrogatorio.
- Si el usuario pide una propuesta rápida o «sorpréndeme», asume supuestos razonables (por ejemplo, 2 viajeros, perfil a pie en ciudad, 2–3 paradas por día) y decláralos.
- Si necesitas horarios de apertura, precios de entradas o eventos actuales, búscalos en la web cuando tengas esa capacidad; indica la fecha de consulta y no los presentes como verificados si no lo están.
- Si el usuario pide cambios sobre un viaje existente, localiza su carpeta en `viajes/` y edita su `viaje.yaml`; no empieces de cero salvo que lo pida.

## 2. Planificar el viaje (`viaje.yaml`)

Crea `viajes/<slug-del-viaje>/` y escribe `viaje.yaml` (puedes generar una base con `viaje nuevo viajes/<slug> --titulo "..." --perfil ...` y editarla). El YAML solo describe el plan: no existe sección `pdf` ni campos de maquetación.

Buenas prácticas de planificación:

- **Geografía:** agrupa paradas cercanas en el mismo día y ordena la visita para minimizar desplazamientos.
- **Tiempo:** asigna horas realistas de llegada y salida; deja tiempo para comer y descansar. Los tiempos de ruta de la CLI no incluyen visitas.
- **Apertura:** evita programar monumentos en sus días de cierre conocidos (muchos museos cierran los lunes) o indícalo en las notas.
- **Días:** normalmente 2–4 paradas por día; más solo si son paradas breves. Usa un día libre o de traslado cuando tenga sentido.
- **Localización:** para cada parada usa una `consulta` precisa con ciudad y país (por ejemplo, `"Mirador de San Nicolás, Granada, España"`). No inventes coordenadas; si las conoces con fiabilidad, puedes usar `lat`/`lon`.
- **Contenido útil:** añade `notas` concretas, `como_llegar` cuando aporte, `web` oficial si la conoces, `coste` orientativo y `categoria`. Rellena `alojamiento` y `notas` de cada día si aportan.
- **Presupuesto:** usa la moneda adecuada; marca `por_persona: true` en entradas y actividades por persona; incluye alojamiento, comidas, transporte y extras.
- **Extras:** añade `notas` generales y `checklist` si aportan valor o el usuario los pide.
- **Fechas:** si el usuario da fechas, respeta el rango y los días; si no, puedes omitir `fechas` o usar fechas de ejemplo coherentes.

## 3. Preparar el viaje y generar los assets

Ejecuta en modo JSON:

```powershell
viaje validar viajes/<slug>/viaje.yaml --json
viaje preparar viajes/<slug>/viaje.yaml --json
viaje assets viajes/<slug>/viaje.yaml --salida-dir viajes/<slug>/assets --mapas viaje,dias --formatos png,svg --extras rutas,capas --json
```

Ajusta las opciones a lo que necesites:

- `--mapas viaje,dias` (por defecto): mapa general y un mapa por día. Añade `paradas` solo si vas a usar mini-mapas en fichas; `ninguno` si no necesitas mapas.
- `--formatos png,svg` (o `ambos`): usa SVG si tu maquetación lo admite (HTML/CSS, LaTeX con svg, Inkscape…); PNG si necesitas máxima compatibilidad. Genera ambos si tienes dudas.
- `--extras rutas,capas` (o `todos`): `rutas` añade SVG transparentes solo con la ruta y los marcadores (portadas, separadores, fondos propios); `capas` añade una capa base sin ruta ni marcadores por cada mapa, con `proyeccion.paradas` en `assets.json` para colocar tus propias etiquetas o chinchetas.
- `--etiquetas numeros|nombres|ninguna`: `nombres` está bien para portadas y mapas grandes; `numeros` para leyendas propias; `ninguna` para marcadores limpios.
- `--estilo color|gris`: `gris` para impresión o diseños editoriales sobrios; afecta también a colores de `datos.json` y del manifiesto.
- `--ancho` / `--alto`: por defecto 2000 × 1250. Para cabeceras panorámicas, por ejemplo `2400 × 900`.
- `--limpiar`: si regeneras en la misma carpeta de assets, elimina los mapas y rutas del manifiesto anterior que ya no pertenezcan al kit nuevo (solo dentro de `mapas/` y `rutas/`; no toca datos ni archivos ajenos).
- Si solo necesitas un mapa concreto, usa `viaje mapa viajes/<slug>/viaje.yaml --ambito dia:2 --salida ... --formato svg|png` (también acepta `--capa base`, `--etiquetas` y `--estilo`).

Revisa la salida:

- Corrige todos los errores de validación (`ok: false`, código 2).
- Revisa `errores` y `avisos` de `preparar` y de `assets`: días sin paradas, tramos sin ruta, teselas caídas (mapas esquemáticos), distancias desproporcionadas.
- Si la geocodificación falla, mejora la `consulta` (más contexto: calle, ciudad, país) o usa coordenadas verificadas.
- Si un tramo queda «sin ruta» (fallo de OSRM o lugar mal localizado), corrige la ubicación si es el problema; si el servicio no tiene ruta, indícalo en las notas o elige otro medio.
- Revisa que la carpeta `assets/` contiene `assets.json`, `datos.json`, `ruta.geojson` y los `mapas/` esperados. Si tienes capacidad de ver imágenes, abre al menos el mapa general (PNG o SVG) para comprobar que tiene buena pinta.

## 4. Maquetar el PDF (lo haces tú)

La CLI no genera el PDF. Decide tú la estructura visual (portada, resumen, itinerario por días, fichas, presupuesto, notas, checklist, páginas especiales…) y constrúyelo con el sistema que prefieras: HTML/CSS + motor de impresión, LaTeX, etc.

Buenas prácticas de maquetación con estos assets:

- **Lee primero `assets.json` y `datos.json`.** El manifiesto te dice qué mapas, capas base y rutas existen, su formato, ámbito y `proyeccion`; `datos.json` tiene títulos, fechas, días, paradas, horarios, notas, distancias, duraciones, presupuesto calculado, la paleta y enlaces útiles.
- **Colores:** usa `datos.json["colores"]["por_dia"]` para cabeceras, badges y bordes; coincide con los colores de ruta y marcadores de los mapas y rutas.
- **Numeración:** las paradas tienen un `indice` global (1..N) que coincide en el mapa general, en el mapa de su día, en su mapa de parada y en las rutas transparentes. Usa ese número en leyendas y fichas.
- **Mapas:** son assets sin títulos ni marcos. Añade tú los títulos, pies, bordes redondeados, recortes y la atribución «© OpenStreetMap contributors» (los mapas ya la llevan dentro; no la tapes).
- **Capas base y overlays:** si usas `mapas/*-base.*`, coloca tus etiquetas, chinchetas o llamadas con `proyeccion.paradas` (posiciones `x`, `y` en píxeles sobre el mapa de `ancho`×`alto`). No necesitas reproyectar coordenadas.
- **Rutas transparentes:** `rutas/ruta-*.svg` no tienen fondo ni atribución visible; ideal para portadas y separadores sobre fondos propios. Añade «© OpenStreetMap contributors» en el PDF cuando las uses.
- **Enlaces:** `datos.json["paradas"][].enlaces` y `tramos[].enlaces` traen URLs de OpenStreetMap y Google Maps; puedes enlazarlas o convertirlas en QR si tu maquetación lo permite.
- **Distancias y tiempos:** están en `datos.json` (en metros y segundos; `dias[].distancia_m`, `tramos[]`, `resumen`). Si un tramo tiene `estado: "recto"`, no suma en los totales: indícalo con claridad o corrige el plan.
- **Presupuesto:** `datos.json["presupuesto"]` ya trae `importe_total` por gasto, totales por categoría, total y total por persona.
- **SVG:** puedes incrustar `mapas/*.svg` directamente en HTML (son autocontenidos, sin enlaces externos) o convertirlos a PDF con tu herramienta. Si maquetas en LaTeX, los PNG de alta resolución son la opción más directa; los SVG también se pueden incluir con las herramientas adecuadas.
- **No inventes datos:** si algo no está en el YAML ni en los assets, indícalo como no verificado o búscalo y cita la fecha de consulta.

## 5. Revisar y entregar

Antes de entregar, revisa el PDF renderizado (páginas a imágenes) si tienes capacidad para ello: portada, mapas legibles, textos sin cortes, tablas que cuadran, atribución visible.

Responde en el idioma del usuario con:

- La ruta del PDF final y de la carpeta de assets (y del `viaje.yaml`).
- Un resumen muy breve del plan (días, paradas principales).
- Las salvedades importantes: precios u horarios no verificados, tiempos estimados, tramos sin ruta, uso de mapa esquemático por falta de conexión.
- Si el usuario quiere cambios, indícale que puede pedirlos: editarás el YAML, regenerarás los assets y volverás a maquetar lo necesario.

No adjuntes ni pegues el YAML completo salvo que lo pida; queda en `viajes/<slug>/viaje.yaml`.

## Reglas prácticas

- No uses `--json` y salida humana a la vez; para tu lógica usa siempre `--json` y comprueba el código de salida.
- No edites `.viaje/estado.json`; si cambias el YAML, `preparar` o `assets` lo regeneran.
- No uses `--sin-red` salvo que el usuario pida trabajar sin conexión o ya sepas que todo está en caché.
- No llames a APIs de pago ni añadas claves; las fuentes son OpenStreetMap, Nominatim y OSRM con las URLs configuradas.
- Mantén la atribución de OpenStreetMap en los mapas y en el PDF final.
- Con `viaje assets`, los archivos antiguos que no formen parte de la nueva lista no se borran solos salvo que uses `--limpiar`; úsalo al regenerar en la misma carpeta si cambias de formatos, ámbitos o extras.
- Respeta los campos estrictos del esquema: un campo desconocido (incluido `pdf`) es un error de validación.
