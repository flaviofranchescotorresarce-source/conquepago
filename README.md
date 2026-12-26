# ¿Con qué pago? — promos que se actualizan solas, gratis

Varias veces al día, GitHub Actions lee las páginas oficiales, copia los precios tal como aparecen (sin IA) y publica la página en GitHub Pages. Todo gratis porque el repositorio es público.

## Puesta en marcha (una sola vez)

1. **Pages:** Settings → Pages → Source: **GitHub Actions**.
2. **Primera corrida:** pestaña Actions → «Refrescar promos» → **Run workflow**.
3. La página queda en `https://<tu-usuario>.github.io/conquepago/`.
4. **Reporte diario:** se crea un issue llamado «Reporte diario de promos» y cada mañana llega ahí un comentario con lo nuevo, los vuelos más baratos, lo más rebajado en farmacia y zapatos, lo que cambió de precio, lo que salió y lo que vence en 3 días. GitHub te lo manda por correo.

**¿A qué hora se actualiza?** Hay seis horarios al día, porque GitHub atrasa las tareas programadas (con un solo horario llegaban unas 7 horas tarde). Si dos caen juntos, el segundo no hace nada. El correo sale una vez por día, con la primera lectura.

## Ganar dinero con la página

Todo se prende desde `web/sitio.json`. Al subirlo, la página se vuelve a publicar sola.

| Campo | Qué poner |
|---|---|
| `url` | La dirección pública. Cámbiala cuando tengas dominio propio: de ahí salen el sitemap, `ads.txt` y las direcciones que ve Google |
| `correo` | El correo de contacto. Mientras esté vacío, la página de contacto no se publica |
| `adsense` | Tu código de editor (`ca-pub-` y 16 números). Agrega el código de Google y `ads.txt` |
| `bloque_anuncio` | El número del bloque que creas en AdSense cuando te aprueban. Dibuja los espacios rotulados «Publicidad» en la portada y las guías |
| `afiliados` | `{"tienda.pe": "https://red.com/clic?url={url}"}`. Los enlaces a esa tienda pasan por el tuyo y se marcan como afiliado |

**Guías:** están en `web/paginas/guias/`. Para agregar una, copia otra, cambia los datos de arriba y escribe el texto. `{{datos dias}}`, `{{datos topes}}`, `{{datos programas}}`, `{{datos cupones}}`, `{{datos arequipa}}` y `{{datos vuelos_aqp}}` ponen tablas con el catálogo del día.

**Editor del catálogo:** ya no lo ve todo el mundo. Se abre agregando `?editar=1` a la dirección.

**Enlaces con filtros:** `?ciudad=AQP`, `?rubro=Viajes` y `?q=pizza` sirven para compartir.

## Qué se lee solo

| Fuente | Qué trae |
|---|---|
| Interbank (Plin) | Solo la pestaña de promos vigentes; las otras pestañas y los términos legales tienen campañas viejas |
| Banco Falabella | Todos sus beneficios, con ciudad, días y fechas |
| Tarjeta Cencosud | Lista de promos, y de su API la vigencia, el código y las ciudades |
| Caja Arequipa | Todas las páginas del programa de beneficios; la vigencia sale de la ficha de cada comercio |
| Diners Club (Modo Travel) | Hoteles, aerolíneas y agencias de todas las ciudades, con la vigencia de cada ficha |
| JetSMART y SKY | La tarifa más baja de cada ruta desde Arequipa, Lima y Cusco, y los días en que se consigue |
| Y tú qué planes (PROMPERÚ) | Paquetes, hoteles y tours de un día en todas las regiones; la agencia, la vigencia y el enlace salen de la ficha de cada oferta |
| Cuponidad | Todos los cupones de sus siete categorías (la portada solo muestra algunos, y al azar) |
| Cuponatic | Viajes, gastronomía, entretenimiento y los destacados de la portada. Belleza, salud, servicios y productos quedan fuera: casi la mitad anuncia rebajas sobre precios «normales» difíciles de creer (una limpieza dental de S/980 a S/25.90) |
| Yape | Las promos de la sección Promos de su app, con código, días y ciudad. Las recopila cada día [El Datero Cuponero](https://eldaterocuponero.com), que publica su lista para que la lean otros programas; cada promo enlaza a su ficha |
| Papa Johns, Bembos, Popeyes, Don Belisario y China Wok | Las promos de su web, incluidas las que piden el código YAPE |
| Falabella (Saga), Oechsle, Inkafarma y Mifarma | Proteína, creatina, omega 3, shampoo e ISDIN; Falabella y Oechsle, también calzado. De cada tema, las de mayor rebaja. Separa el precio para todos del precio con tarjeta CMR o Billetera Sip |
| Footloose y Hush Puppies | Su calzado rebajado, con las tallas que quedan |
| NutriPoint | Las promos de su tienda web |
| Telegram @concuponperu | Ofertas relámpago de hoy y ayer |
| BBVA | **Bloquea a los programas automáticos.** Sus filas se ponen a mano en `data/base.json` |

LATAM y Star Perú también bloquean a los programas automáticos: sus filas se editan a mano en `data/base.json`.

## Qué hace cada archivo

| Archivo | Para qué |
|---|---|
| `data/base.json` | Catálogo base. Las promos sin lector (BCP, BBVA, Scotiabank, operadores…) se editan a mano aquí |
| `data/fuentes/*.json` | Lo último bueno que leyó cada script |
| `data/estado.json` | Qué fuente respondió, cuál falló y cuántas filas quedaron fuera |
| `data/locales.json` | Marcas que el catálogo ya conoce. Si agregas una, ponla también en `LOCALES` de `web/index.html` |
| `data/fichas_*.json` | Fichas ya leídas de Caja Arequipa, Y tú qué planes y Yape. Cada una se vuelve a abrir al mes, o a los 3 días si dice que ya venció, porque muchas se renuevan |
| `data/logos_bbva.json` | Tabla logo → marca para el PDF de BBVA |
| `scripts/comun.py` | Cómo se entiende un texto: precios, topes, fechas, días, ciudad y categoría |
| `scripts/fuentes.py` | La lista de fuentes y los lectores de bancos y cuponeras |
| `scripts/comida.py` | Las webs de las marcas de comida y Yape |
| `scripts/tiendas.py` | Suplementos, cuidado personal y calzado |
| `scripts/viajes.py` | Los lectores de vuelos, paquetes, tours y Diners |
| `scripts/refrescar.py` | Corre los lectores y guarda solo lo que pasa los controles |
| `scripts/build.py` | Une todo y aplica el freno de seguridad |
| `scripts/reporte.py` | Escribe el reporte diario |
| `tests/` | Casos que alguna vez se leyeron mal, para que no vuelvan |
| `web/index.html` | La página |
| `web/sitio.json` | Dominio, correo, AdSense y afiliados |
| `web/paginas/` | Guías y páginas legales |
| `web/img/` | Dibujos que abren cada ficha («Imagen referencial»), con licencia libre. Cuál sale en cada promo se decide en `DIBUJOS`, dentro de `web/index.html` |
| `scripts/sitio.py` | Arma las guías, las páginas legales, el sitemap y lo que ven los buscadores |

## Controles de precisión

- No se publica ninguna fila vencida, repetida, con una rebaja imposible (más de 88 %) o sin un nombre claro.
- Una fuente se guarda solo si trae su mínimo de filas, no cae a menos de la mitad de lo que seguía vigente y, en Interbank, al menos la mitad de las filas corresponden a locales conocidos.
- Excepción: si 3 de los últimos 5 días traen una cantidad parecida (menos de 30 % de diferencia), esa pasa a ser la normal aunque sea menos de la mitad. Así una lectura inflada no congela la fuente para siempre.
- Si una fuente falla, se mantienen sus datos anteriores y el reporte lo dice.
- Si el catálogo quedaría con menos de 210 promos, no se publica nada y el workflow falla (GitHub te manda un correo).

**Precios «antes» en tiendas.** En Falabella y Oechsle también venden terceros, y cada uno escribe su precio normal: algunos ponen el mismo para todo. La ficha dice quién vende; mira el precio final más que el porcentaje.

**Precios de vuelos.** Las dos aerolíneas renuevan sus listas como máximo una vez al día, aunque aquí se lean seis veces. Además, JetSMART los publica sin tasas ni impuestos y SKY no aclara si los incluye: sirven para saber cuándo y a dónde sale barato, no como precio final.

## Tareas de mantenimiento

**Si una web bloquea a GitHub (BBVA).** Corre esa fuente desde tu PC y súbela:

```powershell
py -m pip install -r requirements.txt
py scripts/refrescar.py bbva
git add data; git commit -m "BBVA desde la PC"; git push
```

El push vuelve a publicar la página con esos datos. Puede que también bloquee a tu PC: en ese caso, edita sus filas a mano en `data/base.json`.

**Etiquetar logos de BBVA (unos minutos al mes).** Si la lectura desde tu PC funciona, las imágenes quedan en `debug/logos/`. Cada una se llama como su huella. Agrega a `data/logos_bbva.json` una línea por marca:

```json
{"8f3c1e0a9b2d4c6e-c81e2a": "Bembos"}
```

**Si una web cambió y su lector falla.** El reporte dice cuál. En la corrida de Actions, el archivo «paginas-descargadas» trae la página tal como llegó, para ajustar su lector. Antes de subir el cambio:

```powershell
py -m unittest discover -s tests
```

Si subes el cambio a otra rama, el workflow «Probar lectores» lo prueba contra las webs reales sin publicar nada. Sale en rojo si alguna falla (las que bloquean a los programas, como BBVA, no cuentan).
