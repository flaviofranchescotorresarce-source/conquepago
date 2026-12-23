"""Ofertas de tiendas: suplementos, shampoo, protector solar ISDIN y calzado.

Cada tienda vende miles de productos: de cada tema se guardan solo los de mayor rebaja entre los que la propia tienda destaca.
"""
import json
import re
from collections import Counter
from urllib.parse import quote

from bs4 import BeautifulSoup

from comun import bajar, bonito, fila, norm, recortar

REBAJA_MINIMA = 0.15
POR_TEMA = 12
POR_MARCA = 3  # como mucho tantas de una misma marca, para que no se repita veinte veces la misma proteína
# (lo que se busca, categoría en la página, lo que debe decir el nombre)
TEMAS = [('proteina whey', 'Proteínas y creatina', r'proteina\w*|whey|isolate|gainer'),
         ('creatina', 'Proteínas y creatina', r'creatin\w+'),
         ('omega 3', 'Vitaminas', r'omega\w*|fish oil|aceite de pescado|krill'),
         ('shampoo', 'Shampoo y cabello', r'shampoo\w*|champu'),
         ('isdin', 'Protector solar', r'isdin')]
CALZADO = ['zapatos mujer', 'zapatos hombre', 'zapatillas mujer', 'zapatillas hombre', 'zapatos niños']
ES_SOL = re.compile(r'\b(?:foto\w*|spf|fps|solar\w*|sun\w*|fusion\w*|bloqueador\w*|uv)\b')  # ISDIN también vende serums y limpiadores
ES_CALZADO = r'zapat\w+|sandalias?|botin\w*|botas?|mocasin\w*|ballerinas?|alpargatas?|guillerminas?|tacos|stilettos?|sneakers?|flats?|crocs|zuecos'
NO_ES = re.compile(r'\b(?:perr[oa]s?|gat[oa]s?|mascotas?|cachorros?|canino|felino|veterinari\w+|carro|vehiculos?|alfombras?|'
                   r'jabon\w*|dispensador\w*|shaker|tomatodo|organizador\w*|cordon\w*|plantillas?|limpiador de calzado|muestra)\b')
# el mismo producto en otro sabor o presentación no es otra oferta
VARIANTE = re.compile(r'\b(?:sabor|vainilla|vanilla|chocolate|double|rich|fresa|strawberry|cookies?|and|cream|crema|mani|peanut|butter|'
                      r'platano|banana|lucuma|sin|natural|unflavored|de|con|en|para|un|una|la|el|y|negro|blanco|azul|rojo|marron|beige|'
                      r'rosado|gris|verde|celeste|camel|taupe)\b')


def _vende(quien, sitio, propia):
    """En Falabella y Oechsle también venden terceros, y el precio «antes» lo escribe cada uno."""
    return '' if propia in quien.lower() else f"Lo vende {bonito(quien.strip(' .'))} dentro de {sitio}, que pone el precio de antes"


def _mejores(tienda, productos, categoria, debe_decir, cuantos=POR_TEMA, por_marca=POR_MARCA):
    """Filas de los productos con mayor rebaja. Cada producto: nombre, marca, precio, normal, url y, si hay, tarjeta, medio, nota y tallas."""
    vistos, sirven, de_marca, filas = set(), [], Counter(), []
    for p in productos:
        nombre = norm(f"{p['marca']} {p['nombre']}")
        menor = min(filter(None, (p['precio'], p.get('tarjeta', 0))), default=0)
        normal = p['normal'] or (p['precio'] if p.get('tarjeta') else 0)
        clave = (norm(p['marca']), menor, ' '.join(sorted(set(VARIANTE.sub(' ', norm(p['nombre'])).split()))))
        if not menor or not re.search(rf'\b(?:{debe_decir})\b', nombre) or NO_ES.search(nombre) or clave in vistos:
            continue
        vistos.add(clave)
        if normal and 1 - menor / normal >= REBAJA_MINIMA:
            sirven.append((1 - menor / normal, normal, p))
    for _, normal, p in sorted(sirven, key=lambda x: (-x[0], x[2]['nombre'])):
        de_marca[norm(p['marca'])] += 1
        if p['marca'] and debe_decir != 'isdin' and de_marca[norm(p['marca'])] > por_marca:
            continue
        cuantos -= 1
        if cuantos < 0:
            break
        marca = '' if norm(p['marca']) in ('', 'generico') or norm(p['marca']) in norm(p['nombre']) else f"{bonito(p['marca'])} · "
        detalle = recortar(marca + bonito(p['nombre']), 100 if p.get('tallas') else 140) + (f" · {p['tallas']}" if p.get('tallas') else '')
        cat = 'Piel y belleza' if categoria == 'Protector solar' and not ES_SOL.search(norm(p['nombre'])) else categoria
        extras = {'cat': cat, 'url': p['url'], 'canal': 'WEB', 'prod': 1}
        if p['precio'] < normal:
            filas.append(fila(tienda, 'Promo del local', 'Tienda online', detalle, 'precio', p['precio'], normal, nota=p.get('nota', ''), **extras))
        if p.get('tarjeta') and p['tarjeta'] < p['precio']:
            medio, sin_ella = p['medio'], f"Con otro medio de pago: S/{p['precio']:g}"
            filas.append(fila(tienda, medio, medio, detalle, 'precio', p['tarjeta'], normal,
                              nota=' · '.join(filter(None, [sin_ella, p.get('nota', '')])), **extras))
    return filas


# ── Falabella (Saga): separa el precio para todos del precio con tarjeta CMR ──
def _de_falabella(html):
    datos = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not datos:
        raise RuntimeError('la búsqueda de Falabella ya no trae los productos como datos: probablemente cambió')
    for x in json.loads(datos.group(1))['props']['pageProps'].get('results') or []:
        p = {t['type']: min(float(n.replace(',', '')) for n in t['price']) for t in x.get('prices') or [] if t.get('price')}
        abierto = p.get('eventPrice') or p.get('internetPrice') or p.get('normalPrice') or 0
        yield {'nombre': x['displayName'], 'marca': x.get('brand') or '', 'precio': abierto, 'normal': p.get('normalPrice', 0), 'url': x['url'],
               'tarjeta': p.get('cmrPrice', 0), 'medio': 'Tarjeta CMR Falabella',
               'nota': _vende(x.get('sellerName') or 'falabella', 'falabella.com', 'falabella')}


def leer_falabella_tienda():
    def buscar(que):
        return _de_falabella(bajar(f'https://www.falabella.com.pe/falabella-pe/search?Ntt={quote(que)}', f'saga_{norm(que).replace(" ", "_")}.html'))
    filas = []
    for que, categoria, debe_decir in [*TEMAS, *((que, 'Calzado', ES_CALZADO) for que in CALZADO)]:
        filas += _mejores('Falabella', buscar(que), categoria, debe_decir)
    return filas


# ── Inkafarma y Mifarma: el mismo sistema; además del precio en línea hay otro «exclusivo con Sip» ──
def _de_farmacia(sitio, html):
    estado = BeautifulSoup(html, 'html.parser').select_one('#ng-state')
    datos = json.loads(estado.get_text()) if estado else {}
    busqueda = next((v for k, v in datos.items() if '-ssr:' in k), None)
    if busqueda is None:
        raise RuntimeError('la búsqueda ya no trae los productos como datos: probablemente cambió')
    for x in (busqueda.get('response') or {}).get('rows') or []:
        if not x.get('stock') or x.get('prescription') != 'Venta Libre' or not x.get('presentations'):
            continue
        p = x['presentations'][0]
        en_linea = p.get('regularPrice') or p['price']  # así lo llama la tienda: `price` es el normal y `regularPrice` el rebajado
        yield {'nombre': f"{x['name']} ({p['description'].lower()})", 'marca': x.get('brand') or '', 'precio': en_linea, 'normal': p['price'],
               'url': f"{sitio}/producto/{x['slug']}/{x['id']}", 'tarjeta': p.get('offerPrice') or 0, 'medio': 'Billetera Sip'}


def leer_farmacia(nombre, sitio):
    filas = []
    for que, categoria, debe_decir in TEMAS:
        html = bajar(f'{sitio}/buscador?keyword={quote(que)}', f'{norm(nombre)}_{norm(que).replace(" ", "_")}.html')
        filas += _mejores(nombre, _de_farmacia(sitio, html), categoria, debe_decir)
    return filas


# ── Tiendas con sistema VTEX: Oechsle por su catálogo y Footloose por su buscador ──
def _de_vtex(sitio, productos):
    for x in productos:
        ofertas = [(i, s['commertialOffer'], s.get('sellerName') or '') for i in x['items'] for s in i['sellers'][:1]]
        hay = [(i, o, v) for i, o, v in ofertas if o['AvailableQuantity'] > 0 and o['Price'] > 0]
        if not hay:
            continue
        _, o, vende = min(hay, key=lambda h: h[1]['Price'])
        tallas = [t for i, *_ in hay for t in [(i.get('Talla') or [i.get('name', '')])[0]] if re.fullmatch(r'\d{1,2}(?:[.,]\d)?', str(t).strip())]
        yield {'nombre': x['productName'], 'marca': x.get('brand') or '', 'precio': o['Price'], 'normal': o['ListPrice'],
               'url': x['link'] if x['link'].startswith('http') else sitio + x['link'], 'tallas': tallas, 'vende': vende}


def leer_oechsle():
    sitio, filas = 'https://www.oechsle.pe', []
    for que, categoria, debe_decir in [*TEMAS, *((f'zapatos/{quien}', 'Calzado', ES_CALZADO) for quien in ('mujer', 'hombre', 'ninos'))]:
        lote = json.loads(bajar(f'{sitio}/api/catalog_system/pub/products/search/{quote(que)}', f'oechsle_{norm(que).replace(" ", "_")}.json',
                                params={'O': 'OrderByTopSaleDESC', '_from': 0, '_to': 49}))
        productos = [{**p, 'nota': _vende(p['vende'], 'oechsle.pe', 'oechsle')} for p in _de_vtex(sitio, lote)]
        filas += _mejores('Oechsle', productos, categoria, debe_decir)
    return filas


def _con_tallas(p, tallas):
    """Agrega las tallas que quedan. Un zapato que solo queda en una o dos no se publica."""
    tallas = sorted({float(str(t).replace(',', '.')) for t in tallas})
    if len(tallas) < 3:
        return None
    seguidas = tallas[-1] - tallas[0] == len(tallas) - 1
    return {**p, 'tallas': 'tallas ' + (f'{tallas[0]:g} a {tallas[-1]:g}' if seguidas else ', '.join(f'{t:g}' for t in tallas))}


def leer_footloose():
    sitio = 'https://www.footloose.pe'
    lote = json.loads(bajar(f'{sitio}/_v/api/intelligent-search/product_search/', 'footloose.json',
                            params={'count': 50, 'page': 1, 'sort': 'discount:desc'}))['products']
    productos = filter(None, (_con_tallas(p, p['tallas']) for p in _de_vtex(sitio, lote)))
    return _mejores('Footloose', productos, 'Calzado', ES_CALZADO, 24, por_marca=9)


# ── Hush Puppies: su sección de rebajas ──
def leer_hushpuppies():
    sitio, productos = 'https://hushpuppies.pe', []
    for pagina in range(1, 5):
        lote = json.loads(bajar(f'{sitio}/collections/sale/products.json', f'hushpuppies{pagina}.json', params={'limit': 250, 'page': pagina}))['products']
        for x in lote:
            hay = [v for v in x['variants'] if v['available']]
            if hay and re.search(ES_CALZADO, norm(x['product_type'])):  # en la misma sección hay casacas y carteras
                p = {'nombre': re.sub(r'\s*hush puppies\s*$', '', x['title'], flags=re.I), 'marca': '', 'url': f"{sitio}/products/{x['handle']}",
                     'precio': float(hay[0]['price']), 'normal': float(hay[0]['compare_at_price'] or 0)}
                productos.append(_con_tallas(p, [t for v in hay for t in re.findall(r'^\d{1,2}(?:[.,]\d)?$', v['title'].strip())]))
        if len(lote) < 250:
            break
    # el nombre no siempre dice qué es («Advance Hybrid Lace»): de eso ya se encargó el tipo de producto
    return _mejores('Hush Puppies', filter(None, productos), 'Calzado', r'\w+', 24)
