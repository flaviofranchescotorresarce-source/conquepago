"""Promos de comida: las webs de las marcas del grupo NGR y las de Yape, que solo se ven completas dentro de su app."""
import re

from bs4 import BeautifulSoup

from comun import (bajar, ciudad_de, codigo_de, dias_validos, fechas, fichas_guardadas, fila, limpio, norm, num, reconocer,
                   regiones_en)

# ── Papa Johns, Bembos, Popeyes, Don Belisario y China Wok: todas usan la misma página de promociones ──
# «Con el código yape, por S/20.90 llévate 1 clásica…»: el precio que marca la web es el normal y el rebajado está en el texto
CON_CODIGO = re.compile(r'^con el (?:c[oó]digo|cup[oó]n)\s+(?:de\s+)?(.+?),?\s+por\s+S/\.?\s*([\d.,]+)\s+(?:ll[eé]va(?:te)?\s+)?', re.I)
DE_ENTEL = re.compile(r'\s+a\s+S/\s*([\d.,]+)\s*$', re.I)


def leer_marca(marca, sitio):
    soup = BeautifulSoup(bajar(f'{sitio}/menu/promociones', f'{norm(marca).replace(" ", "")}.html'), 'html.parser')
    dominio, filas = sitio.split('www.')[-1], []
    for t in soup.select('li.product-item'):
        nombre, final = t.select_one('a.product-item-link'), t.select_one('[data-price-type=finalPrice]')
        if not nombre or not final:
            continue
        titulo, que, antes = limpio(nombre), limpio(t.select_one('.product-item-description')), t.select_one('[data-price-type=oldPrice]')
        precio, normal = float(final['data-price-amount']), float(antes['data-price-amount']) if antes else 0
        medio, como, nota, dias = 'Web/app de la marca', '', f'Promo de la web y app de {marca}', dias_validos(f'{titulo}. {que}')
        codigo = CON_CODIGO.search(que) or (DE_ENTEL.search(que) if titulo.lower().startswith('entel') else None)
        if codigo:
            de_quien = codigo[1].strip() if codigo.re is CON_CODIGO else 'Entel'
            normal, precio = precio, num(codigo[2] if codigo.re is CON_CODIGO else codigo[1])
            que = que.replace(codigo[0], '')
            que = que[:1].upper() + que[1:]
            if de_quien.lower() == 'yape':
                medio, nota = 'Yape', f'Solo pidiendo en la web o app de {marca}'
                como = f'Pide en {dominio}, ingresa el código YAPE y paga con Yape'
            else:
                medio, nota, como = 'Código promocional', f'Es para clientes de {de_quien}', f'Ingresa el código que te da {de_quien} en {dominio}'
        filas.append(fila(marca, medio, medio, f'{titulo}: {que}' if que else titulo, 'precio', precio, normal, nota=nota, como=como, dias=dias,
                          canal='A', url=nombre['href']))
    return filas


# ── Yape: sus promos se compran dentro de la app, y las recopila cada día El Datero Cuponero, que publica su lista para que
#    la lean otros programas (eldaterocuponero.com/llms.txt). Cada promo enlaza a su ficha, donde dice cómo canjearla ──
DATERO = 'https://eldaterocuponero.com'
PROMO_DATERO = re.compile(r'^- (.+?): (.+?) · S/ ([\d.,]+)(?: \(antes S/ ([\d.,]+)\))? · Yape · hasta (?:el )?([^·]+?) · (https://\S+)\s*$', re.M)
COLA_DATERO = re.compile(r'(?:\s+a\s+S/\s*[\d.,]+)+(?:\s+c/u)?\s+en\s+.+?\s+con\s+Yape$', re.I)
SIN_FERIADOS = re.compile(r'^no (?:aplica|v[aá]lid[ao])(?: (?:para|en))? feriados:\s*', re.I)  # ya va en las condiciones
MARCA_INTERNA = re.compile(r'\s*(?:\b(?:a\s+)?(?:S/\s*)?\d+\.\d{2}\s*)?\bdic\d\d\b', re.I)  # «2 Tortas A 7.90 Dic26» → «2 Tortas»
RELLENO_YAPE = re.compile(r'stock limitado|exclusiva para pagar con Yape|se paga con Yape|se compra en la app|im[aá]genes referenciales|'
                          r'cambios ni devoluciones|consulta la disponibilidad|secci[oó]n Promos|presenta el c[oó]digo|participantes|'
                          r'a tu manera|a nivel nacional\.?$|pedidos a trav[eé]s de terceros', re.I)


def _ficha_datero(url):
    soup = BeautifulSoup(bajar(url), 'html.parser')
    lineas = (soup.select_one('main') or soup).get_text('\n', strip=True).split('\n')
    if 'Condiciones' not in lineas:
        return {'pasos': '', 'condiciones': []}
    corte = lineas.index('Condiciones')
    fin = next((i for i, x in enumerate(lineas) if i > corte and x.startswith('Esta promo no se compra')), corte + 1)
    inicio = lineas.index('Cómo conseguirla') if 'Cómo conseguirla' in lineas else corte
    return {'pasos': ' '.join(x for x in lineas[inicio + 1:corte] if not x.isdigit()), 'condiciones': lineas[corte + 1:fin]}


def _donde_yape(condiciones):
    """Casi todas valen en todo el país; algunas dicen «Válida en Lima, Arequipa…», «solo en provincia» o «delivery en Lima»."""
    texto = ' '.join(condiciones).lower()
    if 'solo en provincia' in texto:
        return 'AQP,Cusco,Otras'
    if 'delivery en lima' in texto:
        return 'Lima'
    donde = [regiones_en(re.split(r'\b(?:excepto|salvo|no aplica)\b', c, flags=re.I)[0]) for c in condiciones
             if re.match(r'v[aá]lid[ao]s? (?:solo )?en ', c, re.I) and 'nivel nacional' not in c.lower()]
    return ciudad_de(donde[0]) if donde and donde[0] else ''


def leer_yape():
    lista = bajar(f'{DATERO}/llms-full.txt', 'datero.txt')
    promos = PROMO_DATERO.findall(lista.partition('# Promos vigentes')[2].partition('# Ofertas online')[0])
    fichas = fichas_guardadas('fichas_yape.json', [p[-1] for p in promos], _ficha_datero, lambda f: '', hilos=4)
    filas = []
    for nombre, que, precio, antes, hasta, url in promos:
        ficha = fichas.get(url, {'pasos': '', 'condiciones': []})
        condiciones, cierre = ficha['condiciones'], fechas(hasta)
        detalle = SIN_FERIADOS.sub('', ' '.join(MARCA_INTERNA.sub(' ', COLA_DATERO.sub('', que)).split()))
        local, cat = reconocer(nombre, detalle, 'restaurantes')
        codigo = codigo_de(' '.join(condiciones))
        como = ('Cómprala en la sección Promos de la app Yape y muestra el código en el local' if 'dentro de Yape' in ficha['pasos'] else
                'Es por delivery, pagando con Yape: las restricciones dicen dónde pedirla' if 'por delivery' in ' '.join(condiciones) else
                f'En caja, di el código {codigo} y paga con Yape' if codigo else 'Pídela en caja y paga con Yape' if ficha['pasos'] else '')
        maximo = re.search(r'm[aá]ximo (\d)\b', ' '.join(condiciones), re.I)
        filas.append(fila(local, 'Yape', 'Yape', detalle, 'precio', num(precio), num(antes) if antes else 0, vence=cierre[-1].isoformat() if cierre else '',
                          nota=' · '.join(c.rstrip('. ') for c in condiciones if not RELLENO_YAPE.search(c)), como=como, cat=cat, url=url,
                          dias=dias_validos('. '.join(condiciones)), max=int(maximo[1]) if maximo else 0, ciudad=_donde_yape(condiciones),
                          conf='rep'))
    return filas
