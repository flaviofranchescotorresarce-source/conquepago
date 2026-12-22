"""Ofertas de viajes: vuelos (JetSMART y SKY), paquetes (Y tú qué planes) y hoteles y pasajes con Diners Club."""
import json
import re
from datetime import date
from urllib.parse import quote

from bs4 import BeautifulSoup

from comun import (CODIGO, RANGO, a_fila, bajar, casar_local, categoria, codigo_de, fila, hoy_lima, limpio, locales_conocidos, num,
                   precios, regiones_en, vigencia)

# ── Vuelos: las dos aerolíneas publican sus tarifas más bajas por ruta con el mismo sistema ──
AEROLINEAS = {
    'JetSMART': ('https://jetsmart.com/ofertas/es-pe', ('desde-arequipa', 'desde-lima', 'desde-cusco', 'nacionales-peru'),
                 'no incluye tasas ni impuestos: el total sube al pagar'),
    'SKY Airline': ('https://www.skyairline.com/flights/es-pe', ('desde-arequipa', 'desde-lima', 'desde-cusco', 'desde-peru'),
                    'tarifa Basic, solo con bolso de mano · la web no aclara si incluye tasas: mira el total antes de pagar')}
MES_CORTO = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'set', 'oct', 'nov', 'dic']


def _tarifas(html):
    datos = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not datos:
        raise RuntimeError('la página de vuelos ya no trae las tarifas como datos: probablemente cambió')
    guardado = json.loads(datos.group(1))['props']['pageProps']['apolloState']['data']
    return [t for k, v in guardado.items() if k.startswith('StandardFareModule') for t in v.get('fares') or []]


def _dias_texto(dias):
    """[9 feb, 19 feb, 1 mar] → «9 y 19 feb, 1 mar 2027»."""
    meses = {}
    for d in sorted(dias)[:6]:
        meses.setdefault((d.year, d.month), []).append(str(d.day))
    return ', '.join(f"{' y '.join(filter(None, [', '.join(v[:-1]), v[-1]]))} {MES_CORTO[m - 1]}" for (_, m), v in meses.items()) \
        + f' {max(dias).year}'


def leer_aerolinea(nombre):
    """Una fila por ruta con la tarifa más baja y los días en que se consigue."""
    sitio, paginas, aviso = AEROLINEAS[nombre]
    rutas = {}
    for pagina in paginas:
        url = f'{sitio}/vuelos-{pagina}'
        for t in _tarifas(bajar(url, f'{nombre.split()[0].lower()}_{pagina}.html')):
            ida = date.fromisoformat(t['departureDate'])
            precio = num(re.sub(r'[^\d.,]', '', t['formattedTotalPrice']))  # el que se ve en la web, ya redondeado
            if ida <= hoy_lima() or not precio:
                continue
            ruta = (t['originCity'], t['destinationCity'], t['returnDate'] or '')
            clave = (*ruta[:2], bool(ruta[2]))
            if clave not in rutas or precio < rutas[clave]['precio']:
                rutas[clave] = {'precio': precio, 'dias': set(), 'vuelta': ruta[2], 'url': url, 'mon': t['currencyCode'],
                                # la propia aerolínea da el precio en dólares: de ahí sale el tipo de cambio del día
                                'tc': round(t['totalPrice'] / t['usdTotalPrice'], 3) if t['currencyCode'] == 'PEN' else 0}
            if precio == rutas[clave]['precio'] and (not ruta[2] or ruta[2] == rutas[clave]['vuelta']):
                rutas[clave]['dias'].add(ida)
    filas = []
    for (origen, destino, redondo), r in sorted(rutas.items()):
        cuando = f"sale el {_dias_texto(r['dias'])}"
        if redondo:
            cuando = f"{cuando}, vuelve el {_dias_texto({date.fromisoformat(r['vuelta'])})}"
        filas.append(fila(nombre, 'Promo del local', nombre, f"{origen} → {destino} · {'ida y vuelta' if redondo else 'solo ida'}",
                          'precio', r['precio'], vence=max(r['dias']).isoformat(), nota=f'{cuando.capitalize()} · {aviso}',
                          cat='Vuelos', canal='WEB', ciudad=CODIGO.get(origen, 'Otras'),
                          dest=next(iter(regiones_en(destino)), 'Extranjero'), mon='USD' if r['mon'] == 'USD' else '', tc=r['tc'], url=r['url']))
    return filas


# ── Paquetes: el portal de turismo interno de PROMPERÚ ──
# las ofertas de una fiesta que ya pasó siguen en la web: solo valen cerca de esa fecha
EPOCA = {'Semana Santa': (3, 4), 'Fiesta de San Juan': (6,), 'Fiestas Patrias': (7,), 'Fin de Año': (12, 1)}


def leer_ytqp():
    url = 'https://www.ytuqueplanes.com/ofertas'
    soup = BeautifulSoup(bajar(url, 'ytuqueplanes.html'), 'html.parser')
    mes, filas = hoy_lima().month, []
    for t in soup.select('.divCard'):
        campana, destino, titulo, duracion, precio, antes = (
            limpio(t.select_one(x)) for x in ('.spanOferta', '.pDestino', 'h3', '.pDuracion', '.pPrecio', '.pAntes'))
        p, r = precios(precio), precios(antes)
        if not (p and titulo and destino) or mes not in EPOCA.get(campana, (mes,)):
            continue
        duracion = re.sub(r'\b0(\d)', r'\1', duracion.lower())
        filas.append(fila(destino, 'Promo del local', 'Y tú qué planes', f'{titulo} · {duracion}', 'precio', p[0], r[0] if r else 0,
                          nota='Paquete de una agencia publicado por PROMPERÚ · confirma con ella las fechas, qué incluye y si es por persona',
                          cat='Paquetes y tours', dest=destino, canal='WEB', url=f'{url}#:~:text={quote(titulo)}'))
    return filas


# ── Diners Club: hoteles, aerolíneas y agencias. La lista también muestra beneficios vencidos: manda la fecha de cada ficha ──
def leer_diners():
    sitio, enlaces = 'https://establecimientos.dinersclub.pe/modotravel', {}
    for pagina in ('', '/categoria/viajes', '/ciudad/arequipa'):
        soup = BeautifulSoup(bajar(sitio + pagina, f'diners{pagina.replace("/", "_")}.html'), 'html.parser')
        for a in soup.find_all('a', href=re.compile(r'/modotravel/(?!categoria|ciudad)[\w-]+$')):
            enlaces[a['href']] = None
    filas, conocidos = [], locales_conocidos()
    for url in enlaces:
        ficha = BeautifulSoup(bajar(url, f'diners_{url.rsplit("/", 1)[-1]}.html'), 'html.parser')
        nombre, oferta = limpio(ficha.select_one('.bannerDetail__content h5')), limpio(ficha.select_one('.bannerDetail__content--item'))
        legal = limpio(ficha.select_one('.termsDetail__wrapper')).removeprefix('Condiciones').strip(' *')
        if not nombre or not oferta:
            continue
        local = casar_local(nombre, conocidos)
        cat = 'Hospedaje' if re.search('hotel|resort', nombre, re.I) else categoria(f'{nombre} {oferta} {legal[:200]}', 'viajes')
        desde, vence = vigencia(legal)
        lugares = regiones_en(f'{nombre} {legal}') if cat == 'Hospedaje' else []
        codigos = list(dict.fromkeys(filter(None, [codigo_de(legal), *re.findall(r'["“”]([A-Z][A-Z0-9]{2,})["“”]', oferta)])))
        f = a_fila(oferta, local=local or nombre, medio='Diners Club', programa='Diners Club', detalle=oferta.replace('*', ''),
                   desde=desde, vence=vence, cat=cat, canal='WEB', url=url, dest=lugares[0] if len(lugares) == 1 else '',
                   nota=' '.join(f for f in re.split(r'(?<=\.)\s+', legal) if not RANGO.search(f)),  # la vigencia ya va aparte
                   como=f"Usa el código {' o '.join(codigos)}" if codigos else '')
        if f:
            filas.append(f)
    return filas
