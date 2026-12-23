"""Una entrada por fuente: qué lee, qué filas del catálogo reemplaza y cuántas necesita para darse por buena."""
import json
import re
from datetime import datetime, timedelta
from time import sleep

from bs4 import BeautifulSoup

from comun import (CAT_VIAJES, DATA, DEBUG, LIMA, NUM_DIA, a_fila, bajar, casar_local, categoria, ciudad_de, codigo_de,
                   destino_de, dias_validos, fechas, fichas_guardadas, fila, hoy_lima, leer_json, leer_oferta, limites_de, limpio,
                   locales_conocidos, norm, num, precios, reconocer, recortar, regiones_en, vigencia)
from comida import leer_marca, leer_yape
from tiendas import leer_falabella_tienda, leer_farmacia, leer_footloose, leer_hushpuppies, leer_oechsle
from viajes import leer_aerolinea, leer_diners, leer_ytqp

DISPARADOR = re.compile(r'S/\.?\s*\d|\d{1,2}\s*%|2\s*x\s*1', re.I)
# ── Interbank: primero busca datos JSON dentro de la página; si no hay, lee las tarjetas del HTML ──
CLAVES_MARCA = ('marca', 'brand', 'comercio', 'partner', 'store', 'tienda', 'establecimiento')
CLAVES_TITULO = ('title', 'titulo', 'nombre', 'name', 'descripcion', 'description', 'detalle')


def _json_embebidos(html):
    soup = BeautifulSoup(html, 'html.parser')
    for s in soup.find_all('script'):
        txt = s.string or ''
        if not txt.strip():
            continue
        candidatos = [txt]
        if s.get('type') not in ('application/json', 'application/ld+json') and s.get('id') != '__NEXT_DATA__':
            candidatos = re.findall(r'=\s*(\{.*\}|\[.*\])\s*;?\s*$', txt, re.S)
        for c in candidatos:
            try:
                yield json.loads(c)
            except (ValueError, TypeError):
                pass


def _recorrer(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _recorrer(v)
    elif isinstance(o, list):
        for v in o:
            yield from _recorrer(v)


def _valor(d, pistas):
    for k, v in d.items():
        kl = k.lower()
        if any(p in kl for p in pistas) and isinstance(v, (str, int, float)) and str(v).strip():
            return v
    return None


def _num(v):
    ps = precios('S/' + str(v)) if not isinstance(v, (int, float)) else [float(v)]
    return ps[0] if ps else None


def interbank_json(html, conocidos):
    filas = []
    for raiz in _json_embebidos(html):
        for d in _recorrer(raiz):
            promo = _valor(d, ('preciopromo', 'promoprice', 'precio_promo', 'precioplin', 'saleprice', 'offerprice'))
            regular = _valor(d, ('precioregular', 'regularprice', 'precio_regular', 'normalprice', 'oldprice', 'listprice'))
            if promo is None:
                promo = _valor(d, ('precio', 'price'))
            if promo is None or _num(promo) is None:
                continue
            marca = _valor(d, CLAVES_MARCA)
            titulo = _valor(d, CLAVES_TITULO) or ''
            texto = f'{marca or ""} {titulo}'
            local = casar_local(texto, conocidos) or (str(marca) if marca else None)
            if not local:
                continue
            fin = _valor(d, ('fechafin', 'enddate', 'hasta', 'vence', 'vigenciafin', 'fin'))
            ini = _valor(d, ('fechainicio', 'startdate', 'desde', 'inicio'))
            fv = fechas(str(fin)) if fin else []
            fi = fechas(str(ini)) if ini else []
            e = {'conf': 'of'}
            st = _valor(d, ('stock',))
            mx = _valor(d, ('max', 'limite'))
            if st and str(st).isdigit():
                e['stock'] = int(st)
            if mx and str(mx).isdigit():
                e['max'] = int(mx)
            filas.append([local, 'Plin Interbank', 'precio', _num(promo), _num(regular) or 0,
                          fi[0].isoformat() if fi else '', fv[-1].isoformat() if fv else '',
                          str(titulo)[:140], 'Leído de la web de Interbank', 'Plin Interbank', e])
    return filas


A_PRECIO = re.compile(r'\ba\s+(?:solo\s+)?S/\.?\s*(\d+(?:[.,]\d{1,2})?)', re.I)
REGULAR_IBK = re.compile(r'precio\s+regular\s+(?:de\s+)?S/\.?\s*(\d+(?:[.,]\d{1,2})?)', re.I)
# «Adulto S/55.00 (precio regular S/70.00) y niño S/45.00 (…)»: el primer precio con su regular al lado
PAR_IBK = re.compile(r'S/\.?\s*(\d+(?:[.,]\d{1,2})?)\s*\(\s*precio\s+regular\s+(?:de\s+)?S/\.?\s*(\d+(?:[.,]\d{1,2})?)', re.I)


def _marca_ibk(el):
    """Cada marca es un bloque logo + <strong>nombre</strong> + lista de promos: se sube hasta ese bloque."""
    for anc in [el, *el.parents]:
        if anc.name in ('body', 'html', 'main'):
            return None
        nombres = set()
        for s in anc.find_all(['strong', 'b', 'h2', 'h3', 'h4', 'h5', 'h6']):
            li = s.find_parent('li')
            if li is not None and (li is anc or any(p is anc for p in li.parents)):
                continue  # negrita dentro del texto de una promo, no es el nombre
            n = s.get_text(' ', strip=True).rstrip(':')
            if n and len(n) <= 60 and not DISPARADOR.search(n):
                nombres.add(n)
        if len(nombres) == 1:
            return nombres.pop()
        if nombres:  # ya se subió a un contenedor con varias marcas
            return None
    return None


def _promos_ibk(html):
    """(marca, texto) de cada promo vigente. Cada <li> es una; si un texto trae varias pegadas, se separan.

    Solo se mira la pestaña «Todas nuestras promos»: las otras guardan campañas viejas, y los términos legales
    del pie repiten las promos con topes y mínimos que se confunden con precios."""
    soup = BeautifulSoup(html, 'html.parser')
    panel = soup.select_one('#tab-todas-nuestras-promos') or soup.select_one('.a-html-content.is-active')
    if not panel:
        raise RuntimeError('no está la pestaña «Todas nuestras promos»: probablemente cambió la página')
    for li in panel.find_all('li'):
        for seg in re.split(r'(?=¡?\s*Exclusivo con Plin)', limpio(li), flags=re.I):
            if DISPARADOR.search(seg):
                yield _marca_ibk(li), seg.strip()


def _fila_ibk(marca, seg, conocidos):
    marca = re.sub(r'^¡?\s*gana con\s+|\s+y plin\s*!?$', '', marca or '', flags=re.I)  # «¡Gana con InDrive y Plin!»
    local = casar_local(marca, conocidos) or marca or casar_local(seg, conocidos)
    if not local:
        return None
    # «¡Exclusivo con Plin…! Del 01 al 31 de octubre del 2026: 3 Donuts a S/9.90 (precio regular S/16.50). Vigente…»
    cuerpo = seg.split(': ', 1)[1] if ': ' in seg[:160] else seg
    frases = [f.strip() for f in re.split(r'(?<=[.!])\s+(?=[A-ZÁÉÍÓÚ¡])', cuerpo) if f.strip()] or [seg]
    f = a_fila(seg, local=local, medio='Plin Interbank', programa='Plin Interbank', detalle=frases[0].rstrip(' >'),
               nota=' · '.join(frases[1:]) or 'Pagando con QR Plin en el local', ciudad=conocidos.get(local, ''),
               cat='' if local in conocidos else categoria(f'{local} {frases[0]}'))
    if not f:
        return None
    par, m = PAR_IBK.search(cuerpo), A_PRECIO.search(cuerpo)
    if f[2] == 'precio' and (par or m):  # el precio de la promo es el «a S/X»; los «por S/Y» son agregados opcionales
        r = REGULAR_IBK.search(cuerpo)
        f[3] = num(par.group(1) if par else m.group(1))
        f[4] = num(par.group(2)) if par else (num(r.group(1)) if r else 0)
        f[4] = f[4] if f[4] > f[3] else 0
    return f


def leer_interbank():
    url = 'https://interbank.pe/promociones/descuentos/plinpromos'
    html = bajar(url, 'interbank.html')
    conocidos = locales_conocidos()
    filas = interbank_json(html, conocidos)
    if len(filas) >= 20:
        return filas
    return [f for marca, seg in _promos_ibk(html) if (f := _fila_ibk(marca, seg, conocidos))]


# ── BBVA: PDF de provincias, sección Arequipa. La marca sale del logo (tabla de hashes) o del combo ──
POR_COMBO = [(r'\broyal\b|\bcheese\b|queso tocino', 'Bembos'), (r'whopper', 'Burger King'),
             (r'avocado chicken bowl', 'Chili’s'), (r'donut', 'Dunkin'), (r'nuggets?.*piezas|piezas.*nuggets?', 'KFC')]
CIUDADES = ['AREQUIPA', 'CUSCO', 'TRUJILLO', 'CHICLAYO', 'PIURA', 'ICA', 'HUANCAYO', 'TACNA', 'PUNO', 'CAJAMARCA',
            'IQUITOS', 'PUCALLPA', 'TARAPOTO', 'AYACUCHO', 'HUÁNUCO', 'HUANUCO', 'CHIMBOTE', 'JULIACA', 'MOQUEGUA',
            'TUMBES', 'LIMA']


def huella(im):
    """Forma (phash) + color promedio: dos logos iguales de forma pero de otro color no se confunden."""
    import imagehash
    r, g, b = im.resize((1, 1)).getpixel((0, 0))
    return f'{imagehash.phash(im)}-{r:02x}{g:02x}{b:02x}'


def parecidos(a, b):
    import imagehash
    fa, ca = a.split('-')
    fb, cb = b.split('-')
    color = sum(abs(int(ca[i:i + 2], 16) - int(cb[i:i + 2], 16)) for i in (0, 2, 4))
    return imagehash.hex_to_hash(fa) - imagehash.hex_to_hash(fb) <= 4 and color <= 45


def leer_bbva():
    import fitz
    from PIL import Image

    url = ('https://www.bbva.pe/content/dam/public-web/peru/documents/personas/catalogo-promociones/'
           'Catalogo-provincias.pdf')
    pdf = fitz.open(stream=bajar(url, 'bbva.pdf', binario=True), filetype='pdf')
    logos = leer_json(DATA / 'logos_bbva.json', {})
    (DEBUG / 'logos').mkdir(parents=True, exist_ok=True)
    filas, en_aqp = [], False
    for pagina in pdf:
        encabezados = [c for c in CIUDADES if re.search(r'(^|\n)\s*' + c + r'\s*(\n|$)', pagina.get_text())]
        if encabezados:
            en_aqp = 'AREQUIPA' in encabezados
        if not en_aqp:
            continue
        imagenes = []
        for img in pagina.get_images(full=True):
            for rect in pagina.get_image_rects(img[0]):
                if 20 < rect.width < pagina.rect.width * 0.6:
                    imagenes.append(rect)
        for x0, y0, x1, y1, bloque, *_ in pagina.get_text('blocks'):
            if not (precios(bloque) or re.search(r'\d{1,2}\s*%', bloque)):
                continue
            texto = ' '.join(bloque.split())
            local, conf = None, 'of'
            if imagenes:
                cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                rect = min(imagenes, key=lambda r: ((r.x0 + r.x1) / 2 - cx) ** 2 + ((r.y0 + r.y1) / 2 - cy) ** 2)
                pix = pagina.get_pixmap(clip=rect, dpi=72, colorspace=fitz.csRGB, alpha=False)
                im = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
                h = huella(im)
                local = next((m for k, m in logos.items() if parecidos(k, h)), None)
                if not local:
                    pix.save(str(DEBUG / 'logos' / f'{h}.png'))
            nota = 'Pagando con tarjeta BBVA en Arequipa'
            if not local:
                for patron, marca in POR_COMBO:
                    if re.search(patron, texto, re.I):
                        local, conf, nota = marca, 'rep', 'Marca deducida del combo, no confirmada por el logo'
                        break
            f = a_fila(texto, local=local or 'Restaurantes BBVA Arequipa', medio='Tarjeta BBVA', programa='Tarjeta BBVA',
                       detalle=texto, nota=nota, ciudad='AQP', conf=conf)
            if f:
                filas.append(f)
    return filas


# ── Telegram: ofertas relámpago de hoy y ayer ──
TIENDAS_EXTRA = ['Ripley', 'Plaza Vea', 'Tottus', 'Wong', 'Promart', 'Sodimac', 'Real Plaza', 'Hiraoka', 'Coolbox',
                 'Estilos', 'Mercado Libre', 'Amazon', 'Temu', 'AliExpress', 'Shein', 'Adidas', 'Nike', 'Puma',
                 'Juntoz', 'Bata', 'Viale', 'Samsung', 'Xiaomi', 'Lenovo', 'Vivanda', 'Mass', 'Efe', 'La Curacao',
                 'Carsa', 'Saga', 'Paris', 'Linio', 'Joinnus', 'Teleticket', 'Pedidos Ya']
NO_OFERTA = re.compile(r'sorteo|giveaway|gana un|participa|únete al canal|unete al canal|invita a tus', re.I)
SI_OFERTA = re.compile(r'S/\.?\s*\d|\d{1,2}\s*%|oferta|descuento|dscto|cup[oó]n|c[oó]digo|promo|remate|2x1|gratis|liquidaci', re.I)
# el canal escribe «O F E R T A ❗ #tienda ✔ la oferta ‼ condiciones 🌐 enlace 🔥 firma ⚠ hasta cuándo»
SIGNO = {'✔': 'oferta', '‼': 'nota', '🌐': '', '🔥': '', '⚠': 'cierre'}


def _partes_telegram(texto):
    partes, actual = {}, ''
    for trozo in re.split('([' + ''.join(SIGNO) + '])', re.sub(r'https?://\S+|M[aá]s info:|\ufe0f', ' ', texto)):
        if trozo in SIGNO:
            actual = SIGNO[trozo]
        elif actual:
            partes[actual] = (partes.get(actual, '') + ' ' + trozo).strip()
    return {k: re.sub(r'\s+([.,;:])', r'\1', ' '.join(v.split())).strip(' .!') for k, v in partes.items()}


def _tienda_telegram(texto, tiendas):
    for etiqueta in re.findall(r'#(\w+)', texto):  # #mercadolibre → Mercado Libre
        pegada = norm(etiqueta).replace(' ', '')
        return next((t for t in tiendas if norm(t).replace(' ', '') == pegada), 'H&M' if pegada == 'hym' else etiqueta.capitalize())
    return casar_local(texto, tiendas) or 'Concupón'


def leer_telegram():
    html = bajar('https://t.me/s/concuponperu', 'telegram.html')
    soup = BeautifulSoup(html, 'html.parser')
    mensajes = soup.select('.tgme_widget_message')
    if not mensajes:
        raise RuntimeError('La vista web del canal no trajo mensajes (¿cambió o se restringió?)')
    tiendas = list(locales_conocidos()) + TIENDAS_EXTRA
    hoy = hoy_lima()
    salida = []
    for m in mensajes:
        cuando = m.select_one('time[datetime]')
        texto = limpio(m.select_one('.tgme_widget_message_text'))
        if not texto or not cuando:
            continue
        f = datetime.fromisoformat(cuando['datetime']).astimezone(LIMA).date()
        if (hoy - f).days > 1 or NO_OFERTA.search(texto) or not SI_OFERTA.search(texto):
            continue
        partes = _partes_telegram(texto)
        oferta = partes.get('oferta') or re.sub(r'^[\W_]*(?:O F E R T A)?[\W_]*(?:#\w+)?[\W_]*', '', texto)
        leida = leer_oferta(oferta)
        p, r = (leida[1], leida[2]) if leida and leida[0] == 'precio' else (0, 0)
        post = m.get('data-post', '')
        salida.append({'f': f.isoformat(), 't': _tienda_telegram(texto, tiendas), 'o': recortar(oferta, 140), 'p': p, 'r': r,
                       'n': recortar(' · '.join(filter(None, [partes.get('nota'), partes.get('cierre')])), 220),
                       'u': f'https://t.me/{post}' if post else ''})
    return salida


# ── Caja Arequipa: la lista viene en varias páginas y la vigencia solo está en la ficha de cada comercio ──
RELLENO_CAJA = re.compile(r'periodo de vigencia|no son acumulables|para hacer uso de los descuentos', re.I)


def _ficha_caja(url):
    soup = BeautifulSoup(bajar(url, 'caja_ficha.html', minimo=20000), 'html.parser')
    for t in soup(['script', 'style', 'header', 'footer', 'nav']):
        t.decompose()
    texto = '\n'.join(l.strip() for l in soup.get_text('\n').split('\n') if l.strip())
    sleep(1)  # el sitio corta si se le pide de corrido
    return {'texto': re.split(r'\nRestricciones e información adicional', texto.partition('\nDescripción\n')[2])[0]}


def leer_caja():
    base, lista = 'https://www.cajaarequipa.pe/programa-de-beneficios/', {}
    for pagina in range(1, 12):
        soup = BeautifulSoup(bajar(base + (f'{pagina}/' if pagina > 1 else ''), f'caja{pagina}.html', minimo=20000), 'html.parser')
        items = soup.select('.ue_post_grid_item')
        if not items:
            break
        for it in items:
            enlace, datos = it.select_one('.uc_post_title a'), [limpio(d) for d in it.select('.ue-grid-item-meta-data')]
            if enlace and len(datos) == 2:
                lista[enlace['href']] = (limpio(enlace), *datos)
    fichas = fichas_guardadas('fichas_caja.json', list(lista), _ficha_caja, lambda f: vigencia(f['texto'].partition('\nLocales\n')[0])[1])
    filas = []
    for url, (nombre, rubro, dscto) in lista.items():
        if url not in fichas:
            continue
        cuerpo, _, sedes = fichas[url]['texto'].partition('\nLocales\n')
        titular, _, reglas = cuerpo.partition('RESTRICCIONES:')
        titular = [l.capitalize() if l.isupper() else l for l in titular.split('\n')[1:] if l.strip()]  # la 1.ª línea repite el nombre
        oferta = leer_oferta(dscto) or leer_oferta('. '.join(titular))
        if not oferta:
            continue
        desde, vence = vigencia(cuerpo)
        donde = regiones_en(' '.join([nombre, cuerpo.split('\n')[0], sedes]))
        en_todas_partes = 'nivel nacional' in sedes.lower() or (not donde and 'http' in sedes)
        local, cat = reconocer(nombre, ' '.join(titular), rubro)
        reglas = [l for l in reglas.split('\n') if l.strip() and not RELLENO_CAJA.search(l)]
        filas.append(fila(local, 'Tarjeta Caja Arequipa', 'Tarjeta Caja Arequipa', ' · '.join(titular[:2]) or dscto, *oferta[:3],
                          desde, vence, nota=' · '.join(reglas + ([] if vence else ['La web no dice hasta cuándo vale: confirma antes de ir'])),
                          ciudad='' if en_todas_partes else ciudad_de(donde) or 'AQP', cat=cat, url=url, dias=dias_validos(cuerpo),
                          como=f'Usa el código {codigo_de(cuerpo)}' if codigo_de(cuerpo) else '', **limites_de(cuerpo)))
    return filas


# ── Tarjeta Cencosud: la lista trae el descuento y su API, la vigencia, el rubro y las ciudades ──
SITIO_CENCO = 'https://www.tarjetacencosud.pe'
LUGAR_CENCO = {'lima': 'Lima', 'callao': 'Lima', 'arequipa': 'Arequipa', 'cusco': 'Cusco'}


def leer_cencosud():
    soup = BeautifulSoup(bajar(f'{SITIO_CENCO}/promociones/', 'cencosud.html'), 'html.parser')
    tarjetas = {t.select_one('a.link')['data-item']: t for t in soup.select('.promo-item') if t.select_one('a.link[data-item]')}
    ids, fichas = list(tarjetas), {}
    for i in range(0, len(ids), 100):
        lote = bajar(f'{SITIO_CENCO}/wp-json/wp/v2/promotion', f'cencosud{i}.json',
                     params={'include': ','.join(ids[i:i + 100]), 'per_page': 100, '_fields': 'id,title,content,class_list'})
        fichas.update({str(f['id']): f for f in json.loads(lote)})
    filas = []
    for i, t in tarjetas.items():
        nombre, oferta, condicion = (limpio(t.select_one(x)) for x in ('.desc label', '.desc h4', '.desc .disc'))
        ficha = fichas.get(i, {'title': {'rendered': ''}, 'content': {'rendered': ''}, 'class_list': []})
        clases = ficha['class_list'] if isinstance(ficha['class_list'], list) else list(ficha['class_list'].values())
        rubro = next((c.split('-', 1)[1] for c in clases if c.startswith('promotion_cat-')), '')
        donde = [c.split('-', 1)[1] for c in clases if c.startswith('place-')]
        legal = limpio(BeautifulSoup(ficha['content']['rendered'], 'html.parser'))
        cuando = legal.partition('Vigencia')[2].partition('Condiciones')[0][:160] or legal[:600]
        desde, vence = vigencia(cuando)
        if re.fullmatch(r'Pagando con (?:tu )?Tarjeta Cencosud', condicion):  # «Hasta 30% adicional», ¿en qué? Lo dice el título
            condicion = limpio(BeautifulSoup(ficha['title']['rendered'], 'html.parser'))
        elif norm(nombre).startswith('metro almac'):
            condicion += ' · En Metro Almacén'
        texto = f'{oferta}. {condicion}'
        local, cat = reconocer('Aerolíneas' if nombre == 'Viajes' else nombre, texto, rubro.replace('-', ' '))
        if re.search(r'cuotas\s+sin\s+inter', texto, re.I) and rubro != 'viajes' and 'Latam' not in texto:
            continue  # pagar en cuotas no es un descuento: solo se guarda en pasajes, donde sí decide con qué pagar
        codigo = codigo_de(condicion) or codigo_de(legal)
        f = a_fila(texto, local=local, medio='Tarjeta Cencosud', programa='Tarjeta Cencosud', cat=cat, desde=desde, vence=vence,
                   detalle=' · '.join(filter(None, [oferta, condicion.strip(' ·')])), nota='Pagando el total con tu Tarjeta Cencosud',
                   ciudad='' if 'nivel-nacional' in donde else ciudad_de([LUGAR_CENCO.get(d, d) for d in donde]),
                   dias=dias_validos(texto) or dias_validos(cuando),
                   como=f'Usa el código {codigo}' if codigo else '', url=t.select_one('a.link')['href'])
        if f:
            filas.append(f)
    return filas


# ── Banco Falabella: la página trae la lista completa como datos, con comercio, regiones, días y fechas ──
NO_ES_PROMO = re.compile(r'TREA|tasa|tipo de cambio|membres[ií]a CMR|reposici[oó]n|retiros?|adviento|tus beneficios|te premian|'
                         r'en cuotas', re.I)
VERSION_BF = re.compile(r'\s+(?:signature|platinum|cuenta sueldo|nuevo|\d+)$', re.I)  # «Cabify Platinum» es Cabify con otra tarjeta
NOMBRE_BF = {'Cuenta Sueldo': 'Tottus', 'Card general Miércoles Gourmet': 'Miércoles Gourmet', 'Beneficio Repsol Exclusivo': 'Repsol'}


def _fecha_falabella(s):
    """Las que terminan en Z van en hora de Londres: «2027-01-01T04:59Z» es el 31 de diciembre en Lima."""
    return datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(LIMA).date().isoformat() if s.endswith('Z') else s[:10]


def _con_que_falabella(tarjetas, enlace, sueldo):
    if sueldo or 'cuenta-para-todos' in enlace:
        return 'Solo si recibes tu sueldo en Banco Falabella' if sueldo else 'Solo con Cuenta para Todos'
    tarjetas = list(dict.fromkeys(t.replace('Tarjeta Banco Falabella Débito', 'Tarjeta Débito Banco Falabella') for t in tarjetas))
    if len(tarjetas) == 1:
        return f'Solo con {tarjetas[0]}'
    return 'Con tarjeta CMR o débito de Banco Falabella' if any('Débito' in t for t in tarjetas) else 'Con tarjeta de crédito CMR'


def _detalle_falabella(oferta, antes, cifra, despues, que, aclara):
    """«Combo a | S/12.90 | SÚPERPRECIO» + «Cheese, papa y gaseosa»: la cifra ya se ve aparte, así que queda lo que explica."""
    tipo, valor, regular, _ = oferta
    if tipo == 'precio' and re.search('juega', f'{antes}{despues}{que}', re.I):
        que = f'Paga S/{valor:g} y juega S/{regular:g}'
    elif tipo == 'precio':
        antes = re.sub(r'^(?:combo|entrada)?\s*a?$|\s+a$', '', antes, flags=re.I)
        que = f'{antes}: {que}' if antes and que else antes or que or despues.capitalize()
    elif tipo == 'porcentaje' and '%' not in que:
        nexo = '' if re.match(r'(?:en|con|por|para|y|o|a)\b', que, re.I) or not que else 'en '
        que = f"{'Hasta ' if antes.lower().startswith('hasta') else ''}{valor}% {nexo}{que[:1].lower()}{que[1:]}"
    elif tipo in ('monto', 'variable'):
        gancho = ' '.join(p if 'S/' in p else p.lower() for p in f'{antes} {cifra} {despues}'.split())
        que = f'{gancho[:1].upper()}{gancho[1:]}: {que[:1].lower()}{que[1:]}' if que else gancho
    return ' · '.join(filter(None, [que, aclara]))


def leer_falabella():
    html = bajar('https://www.bancofalabella.pe/promociones', 'falabella.html')
    datos = ''.join(json.loads(x) for x in re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', html))
    lista = re.search(r'"benefitCardsData":\s*(?=\[)', datos)
    if not lista:
        raise RuntimeError('la página ya no trae la lista de beneficios: probablemente cambió')
    beneficios, _ = json.JSONDecoder().raw_decode(datos, lista.end())
    filas = []
    for t in beneficios:
        b, tarjetas = t['benefitCard'], t.get('creditCards') or []
        antes, cifra, despues, que, aclara = (' '.join((b.get(k) or '').split()).strip(' -¡!*') for k in (
            'topDiscountText', 'centerDiscountText', 'bottomDiscountText', 'title', 'description'))
        texto = f'{que} {antes} {cifra} {despues}. {aclara}'
        oferta = None if NO_ES_PROMO.search(texto) else leer_oferta(texto)
        if not oferta:
            continue
        nombre = ' '.join(t['benefitTitle'].split())
        sueldo = not any('CMR' in x for x in tarjetas) and bool(re.search('cuenta sueldo', f'{nombre} {tarjetas}', re.I))
        nombre = 'Tottus' if 'en Tottus' in aclara else NOMBRE_BF.get(nombre) or VERSION_BF.sub('', nombre)
        nombre = NOMBRE_BF.get(nombre, nombre)
        local, cat = reconocer(nombre, texto)
        medio = 'Cuenta sueldo Falabella' if sueldo else 'Tarjeta CMR Falabella'
        dias = b.get('discountDays') or []
        filas.append(fila(local, medio, medio, _detalle_falabella(oferta, antes, cifra, despues, que, aclara), *oferta[:3],
                          desde=_fecha_falabella(b['initDate'] or ''), vence=_fecha_falabella(b['endDate'] or ''),
                          nota=_con_que_falabella(tarjetas, b['linkUrl'], sueldo), cat=cat, ciudad=ciudad_de(t.get('region') or []),
                          dias=sorted(NUM_DIA[norm(d)] for d in dias) if len(dias) < 7 else [],
                          url='https://www.bancofalabella.pe' + b['linkUrl'], **oferta[3]))
    return filas


# ── Cuponeras: cada cupón es una tarjeta con su comercio, su precio y sus días ──
def _ciudad_cupon(local, texto):
    """Casi todos los cupones son de Lima: solo se salvan los que nombran otra ciudad y los de cadenas con locales en todo el país."""
    if re.search(r'\bnacional\b|\bprovincias?\b', texto, re.I):
        return ''
    return ciudad_de(regiones_en(texto)) or locales_conocidos().get(local, 'Lima')


def _fila_cupon(programa, comercio, titulo, lugar, precio, regular, url, dias=(), nota='', pista=''):
    local, cat = reconocer(comercio, titulo, pista)
    viaje = pista == 'viajes' or cat in CAT_VIAJES
    destino = destino_de(f'{titulo} {lugar}') if viaje else ''
    desde, vence = vigencia(titulo)
    return fila(local, programa, programa, titulo, 'precio', precio, regular, desde, vence, nota or f'Compra el cupón en {programa}',
                cat=cat, dest=destino, dias=sorted(dias), url=url,
                ciudad='' if viaje else _ciudad_cupon(local, f'{titulo} {lugar} {url.rsplit("/", 1)[-1].replace("-", " ")}'))


# la portada solo muestra una parte: la lista completa está repartida en estas categorías
CATEGORIAS_CUPONIDAD = {'viajes-3': 'viajes', 'restaurantes-5': 'restaurantes', 'entretenimiento-7': 'entretenimiento',
                        'belleza-4': 'belleza', 'salud-6': 'salud', 'productos-2': 'productos', 'servicios-1': ''}
DIA_CUPONIDAD = {'lun': 1, 'mar': 2, 'mie': 3, 'jue': 4, 'vie': 5, 'sab': 6, 'dom': 0}


def leer_cuponidad():
    sitio, filas = 'https://cuponidad.pe', {}
    portada = BeautifulSoup(bajar(f'{sitio}/', 'cuponidad.html'), 'html.parser')
    # solo el carrusel de la portada dice el precio normal
    normales = {a['href']: num(limpio(a.select_one('.featured_home__price_original')).strip('S/ ') or '0')
                for a in portada.select('.container__featured_home a[href]')}
    for categoria_web, pista in CATEGORIAS_CUPONIDAD.items():
        soup = BeautifulSoup(bajar(f'{sitio}/{categoria_web}', f'cuponidad_{categoria_web}.html'), 'html.parser')
        for t in soup.select('.container__thumbnail'):
            enlace, precio = t.find('a', href=True), precios(limpio(t.select_one('.cd2-offer__amount')))
            if not enlace or not precio or enlace['href'] in filas:
                continue
            cuando = t.select_one('.cd2-offer__days')
            marcados = {DIA_CUPONIDAD[norm(limpio(d))] for d in t.select('.cd2-offer__day.is-on')
                        if 'cd2-offer__day--holiday' not in d['class']}
            sin_feriados = cuando is not None and 'no feriados' in cuando.get('title', '').lower()
            href = enlace['href']
            filas[href] = _fila_cupon('Cuponidad', limpio(t.select_one('.thumbnail__provider')), limpio(t.select_one('.thumbnail__title')),
                                      limpio(t.select_one('.thumbnail__place')), precio[0], normales.get(href, 0), sitio + href,
                                      marcados if len(marcados) < 7 else (),
                                      'Compra el cupón en Cuponidad' + (' · no vale en feriados' if sin_feriados else ''), pista)
    return list(filas.values())


# Cuponatic llena sus categorías desde este servicio. Belleza, salud, servicios y productos quedan fuera a propósito: casi la
# mitad anuncia rebajas de más de 60 % sobre un precio «normal» difícil de creer (una limpieza dental, de S/980 a S/25.90)
SERVICIO_CUPONATIC = 'https://pe-api.cuponatic-latam.com/api2/cdn/descuentos/menu'
CATEGORIAS_CUPONATIC = {'viajes-y-turismo': 'viajes', 'gastronomia': 'restaurantes', 'entretenimiento': 'entretenimiento'}


def _de_cuponatic(c, pista):
    titulo, comercio = ' '.join(c['titulo'].split()), ' '.join((c['nombre_empresa'] or '').split())
    lugares = ' '.join(d.rsplit(',', 1)[-1] for d in c.get('direcciones') or [])
    if norm(comercio) in ('', 'cuponatic'):  # los tours los vende Cuponatic: la marca o el destino están en el título
        comercio = casar_local(titulo, locales_conocidos()) or destino_de(titulo) or 'Cuponatic'
    f = _fila_cupon('Cuponatic', comercio, titulo, lugares, float(c['valor_oferta_plano']), (precios(c['valor_original'] or '') or [0])[0],
                    c['url_desktop'], dias_validos(titulo),
                    'Compra el cupón en Cuponatic' + (' · el precio cambia según la opción que elijas' if c['mostrar_label_desde'] else ''), pista)
    cierre = c['fecha_termino'][:10]
    f[6] = f[6] or (cierre if cierre <= (hoy_lima() + timedelta(days=365)).isoformat() else '')  # muchos ponen 2031: es «sin fecha»
    return f


def leer_cuponatic():
    filas = {}
    for menu, pista in CATEGORIAS_CUPONATIC.items():
        for pagina in range(1, 10):
            lote = json.loads(bajar(f'{SERVICIO_CUPONATIC}/{menu}', f'cuponatic_{menu}{pagina}.json',
                                    params={'ciudad': 'Lima', 'v': 22, 'page': pagina}))
            for c in lote:
                if c['estado_venta'] == 'disponible' and c['id_descuento'] not in filas:
                    filas[c['id_descuento']] = _de_cuponatic(c, pista)
            if len(lote) < 100:
                break
    # la portada destaca además algunos de las otras categorías
    soup = BeautifulSoup(bajar('https://www.cuponatic.com.pe/', 'cuponatic.html'), 'html.parser')
    for t in soup.select('article.prod_track[data-price]'):
        if t['data-id'] not in filas:
            filas[t['data-id']] = _fila_cupon(
                'Cuponatic', t['data-brand'] or t['data-nombre'], t['data-nombre'], t.get('data-coordenadas', ''), float(t['data-price']),
                (precios(limpio(t.select_one('.antes'))) or [0])[0], t.find('a', href=True)['href'])
    return list(filas.values())


# ── NutriPoint: la tienda de suplementos, desde su propia API ──
def leer_nutripoint():
    sitio = 'https://www.nutripoint.com.pe'
    productos = json.loads(bajar(f'{sitio}/api/catalog_system/pub/products/search/promociones', 'nutripoint.json',
                                 params={'_from': 0, '_to': 49, 'O': 'OrderByBestDiscountDESC'}))
    filas = []
    for p in productos:
        ofertas = [v['commertialOffer'] for i in p['items'] for v in i['sellers']]
        ofertas = [o for o in ofertas if o['AvailableQuantity'] > 0 and o['Price'] < o['ListPrice']]
        if ofertas:
            o = min(ofertas, key=lambda x: x['Price'])
            filas.append(fila('NutriPoint', 'Promo del local', 'Promo del local', p['productName'].capitalize(), 'precio', o['Price'],
                              o['ListPrice'], nota='Precio de la tienda web de NutriPoint', canal='A', prod=1, url=f'{sitio}/{p["linkText"]}/p'))
    return filas


def es(local=None, programa=None, ciudad=None, menos=()):
    def f(fila):
        return ((local is None or fila[0] == local) and (programa is None or fila[9] in programa) and fila[0] not in menos
                and (ciudad is None or (fila[10] or {}).get('ciudad') == ciudad))
    return f


MARCAS = [('Papa Johns', 'https://www.papajohns.com.pe'), ('Bembos', 'https://www.bembos.com.pe'),
          ('Popeyes', 'https://www.popeyes.com.pe'), ('Don Belisario', 'https://www.donbelisario.com.pe'),
          ('China Wok', 'https://www.chinawok.com.pe')]
VUELOS = {'LATAM', 'SKY Airline', 'JetSMART', 'Star Perú', 'Despegar'}

FUENTES = [
    {'id': 'interbank', 'leer': leer_interbank, 'minimo': 40, 'clave': True,
     'propias': es(programa={'Plin Interbank'}), 'ver': ['Plin Interbank']},
    {'id': 'telegram', 'leer': leer_telegram, 'minimo': 0, 'relampago': True, 'propias': None, 'ver': []},
    {'id': 'bbva', 'leer': leer_bbva, 'minimo': 5, 'propias': es(programa={'Tarjeta BBVA'}, ciudad='AQP'), 'ver': ['Tarjeta BBVA']},
    {'id': 'caja_arequipa', 'leer': leer_caja, 'minimo': 8, 'propias': es(programa={'Tarjeta Caja Arequipa'}),
     'ver': ['Tarjeta Caja Arequipa']},
    {'id': 'falabella', 'leer': leer_falabella, 'minimo': 60, 'ver': ['Tarjeta CMR Falabella', 'Cuenta sueldo Falabella'],
     # las de la tienda Falabella siguen a mano: el banco no las publica en su lista
     'propias': es(programa={'Tarjeta CMR Falabella', 'Cuenta sueldo Falabella'}, menos={'Falabella'})},
    {'id': 'cencosud', 'leer': leer_cencosud, 'minimo': 40, 'propias': es(programa={'Tarjeta Cencosud'}), 'ver': ['Tarjeta Cencosud']},
    {'id': 'cuponatic', 'leer': leer_cuponatic, 'minimo': 60, 'propias': es(programa={'Cuponatic'}), 'ver': ['Cuponatic']},
    {'id': 'cuponidad', 'leer': leer_cuponidad, 'minimo': 100, 'propias': es(programa={'Cuponidad'}), 'ver': ['Cuponidad']},
    # ── comida: las webs de las marcas y Yape ──
    *({'id': norm(marca).replace(' ', ''), 'leer': lambda marca=marca, sitio=sitio: leer_marca(marca, sitio), 'minimo': 5,
       'propias': es(marca, {'Web/app de la marca'}), 'ver': ['Web/app de la marca']} for marca, sitio in MARCAS),
    # Rappi y PedidosYa pagando con Yape siguen a mano: no salen en esa lista
    {'id': 'yape', 'leer': leer_yape, 'minimo': 15, 'propias': lambda r: r[9] == 'Yape' and r[0] not in ('Rappi', 'PedidosYa'), 'ver': ['Yape']},
    # ── tiendas: suplementos, cuidado personal y calzado ──
    {'id': 'saga', 'leer': leer_falabella_tienda, 'minimo': 30, 'propias': es('Falabella', {'Tienda online'}), 'ver': ['Tienda online']},
    {'id': 'oechsle', 'leer': leer_oechsle, 'minimo': 20, 'propias': es('Oechsle', {'Tienda online'}), 'ver': ['Tienda online']},
    {'id': 'inkafarma', 'leer': lambda: leer_farmacia('Inkafarma', 'https://inkafarma.pe'), 'minimo': 15,
     'propias': es('Inkafarma', {'Tienda online'}), 'ver': ['Tienda online']},
    {'id': 'mifarma', 'leer': lambda: leer_farmacia('Mifarma', 'https://www.mifarma.com.pe'), 'minimo': 15,
     'propias': es('Mifarma', {'Tienda online'}), 'ver': ['Tienda online']},
    {'id': 'footloose', 'leer': leer_footloose, 'minimo': 5, 'propias': es('Footloose', {'Tienda online'}), 'ver': ['Tienda online']},
    {'id': 'hushpuppies', 'leer': leer_hushpuppies, 'minimo': 8, 'propias': es('Hush Puppies', {'Tienda online'}), 'ver': ['Tienda online']},
    {'id': 'nutripoint', 'leer': leer_nutripoint, 'minimo': 3, 'propias': es('NutriPoint', {'Promo del local'}), 'ver': []},
    # ── viajes ──
    {'id': 'jetsmart', 'leer': lambda: leer_aerolinea('JetSMART'), 'minimo': 8,
     'propias': es('JetSMART', {'Promo del local', 'JetSMART'}), 'ver': ['JetSMART']},
    {'id': 'sky', 'leer': lambda: leer_aerolinea('SKY Airline'), 'minimo': 8,
     'propias': es('SKY Airline', {'Promo del local', 'SKY Airline'}), 'ver': ['SKY Airline']},
    {'id': 'ytuqueplanes', 'leer': leer_ytqp, 'minimo': 80, 'propias': es(programa={'Y tú qué planes'}), 'ver': ['Y tú qué planes']},
    {'id': 'diners', 'leer': leer_diners, 'minimo': 3, 'ver': ['Diners Club'],
     'propias': lambda r: r[9] == 'Diners Club' and (r[0] in VUELOS or r[10].get('cat') in CAT_VIAJES)},
]
