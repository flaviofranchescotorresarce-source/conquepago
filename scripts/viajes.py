"""Ofertas de viajes: vuelos (JetSMART y SKY), paquetes, hoteles y tours (Y tú qué planes) y beneficios de Diners Club."""
import json
import re
from datetime import date

from bs4 import BeautifulSoup

from comun import (CODIGO, RANGO, a_fila, bajar, bonito, casar_local, categoria, codigo_de, fechas, fichas_guardadas, fila, hoy_lima,
                   limpio, locales_conocidos, num, precios, regiones_en, vigencia)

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


# ── Paquetes, hoteles y tours: el portal de turismo interno de PROMPERÚ ──
YTQP = 'https://www.ytuqueplanes.com'
TIPOS_YTQP = {1: 'Paquetes y tours', 2: 'Hospedaje', 3: 'Tours de un día'}  # sus tres pestañas
# las ofertas de una fiesta que ya pasó siguen en la web: si no dicen hasta cuándo valen, solo sirven cerca de esa fecha
EPOCA = {'Semana Santa': (3, 4), 'Fiesta de San Juan': (6,), 'Fiestas Patrias': (7,), 'Fin de Año': (12, 1)}
DURACION = {'full day (día completo)': 'día completo', 'half day (mitad de día)': 'medio día'}
DICE_VIGENCIA = re.compile(r'v[aá]lid|vigen|vencim|hasta|aplica|viajar', re.I)
EXCEPCION = re.compile(r'\b(?:no\s+(?:es\s+|son\s+)?(?:aplican?|v[aá]lid)|excepto|salvo|a\s+excepci[oó]n)', re.I)
_GENTE = r'(?:pers+on\w*|pasajeros|participantes|pax|adultos|cupos)'
MIN_PERSONAS = re.compile(rf'm[ií]nim[oa]\s+de\s+{_GENTE}[^.\d]{{0,30}}0?(\d{{1,2}})\b|m[ií]nim[oa][^.\d]{{0,25}}0?(\d{{1,2}})\)?\s*{_GENTE}|'
                          rf'(?:a\s+partir\s+de|desde)\s+0?(\d{{1,2}})\s*{_GENTE}|\b0?(\d{{1,2}})\s*{_GENTE}\s+(?:como\s+)?m[ií]nimo', re.I)
SIN_FERIADOS = re.compile(r'\bno\s+(?:es\s+)?(?:aplican?|v[aá]lid[oa]s?|incluye)\b[^.\n]{0,40}\b(?:feriado|festiv)', re.I)


def _vence_ytqp(texto):
    """Hasta cuándo vale, según las frases que lo dicen («Válido hasta el 31/12/26», «vigente todo el 2026»). Lo que viene
    después de «no aplica…» o «excepto…» son fechas en que NO vale, no el cierre."""
    cierres = ['']
    for frase in re.split(r'\n|(?<=[a-zñáéíóú\d)])[.;]\s*|,\s*(?=v[aá]lid|vigen)', texto):
        frase = EXCEPCION.split(frase)[0]
        if DICE_VIGENCIA.search(frase):
            anios = re.findall(r'\b20\d\d\b', frase)
            cierres.append(vigencia(frase)[1] if fechas(frase) else f'{max(anios)}-12-31' if anios else '')
    return max(cierres)


def _ficha_ytqp(numero):
    d = json.loads(bajar(f'{YTQP}/api/detalle/oferta', datos={'Id': int(numero)}))
    soup = BeautifulSoup(d['Html'] or '', 'html.parser')
    terminos = next((a for a in soup.select('.divAcordeon') if limpio(a.select_one('.btnAcordeon')).startswith('Términos')), None)
    return {'url': f"{YTQP}/ofertas/{d['Url']}", 'agencia': limpio(soup.select_one('.pAgencia span')),
            'texto': terminos.select_one('.divAcordeonBody').get_text('\n', strip=True) if terminos else ''}


def _nota_ytqp(ficha, vence):
    texto, minimo = ficha['texto'], MIN_PERSONAS.search(ficha['texto'])
    personas = int(next(filter(None, minimo.groups()))) if minimo else 0
    return ' · '.join(filter(None, [
        f"La ofrece {bonito(ficha['agencia']) or 'una agencia'}", f'mínimo {personas} personas' if personas > 1 else '',
        'precio por persona' if re.search('por persona', texto, re.I) else 'pregunta si el precio es por persona',
        'no vale en feriados' if SIN_FERIADOS.search(texto) else '', '' if vence else 'no dice hasta cuándo vale: confirma antes de pagar']))


def leer_ytqp():
    tarjetas = {}
    for tipo, cat in TIPOS_YTQP.items():
        # la página abre con los paquetes; los hoteles y los tours los pide aparte, al tocar cada pestaña
        html = json.loads(bajar(f'{YTQP}/api/filtrar/oferta', f'ytuqueplanes{tipo}.json', datos={
            'TipoOferta': tipo, 'ProvinciaId': '', 'Duracion': '', 'Categoria': '', 'Orden': ''}))['Html'] or ''
        lista = {re.search(r'mostrarDetalleOferta\((\d+)', str(t))[1]: (cat, t) for t in BeautifulSoup(html, 'html.parser').select('.divCard')}
        if not lista:
            raise RuntimeError(f'la lista de {cat.lower()} vino vacía: probablemente cambió la página')
        tarjetas.update(lista)
    fichas = fichas_guardadas('fichas_ytuqueplanes.json', list(tarjetas), _ficha_ytqp, lambda f: _vence_ytqp(f['texto']), hilos=5)
    mes, filas = hoy_lima().month, []
    for numero, (cat, t) in tarjetas.items():
        campana, destino, titulo, duracion, precio, antes = (
            limpio(t.select_one(x)) for x in ('.spanOferta', '.pDestino', 'h3', '.pDuracion', '.pPrecio', '.pAntes'))
        p, r = precios(precio), precios(antes)
        if numero not in fichas or not (p and titulo and destino):
            continue
        vence = _vence_ytqp(fichas[numero]['texto'])
        if not vence and mes not in EPOCA.get(campana, (mes,)):
            continue
        duracion = re.sub(r'\b0(\d)', r'\1', duracion.lower())
        filas.append(fila(destino, 'Promo del local', 'Y tú qué planes', f'{bonito(titulo)} · {DURACION.get(duracion, duracion)}', 'precio',
                          p[0], r[0] if r else 0, vence=vence, nota=_nota_ytqp(fichas[numero], vence), cat=cat, canal='WEB',
                          dest=next(iter(regiones_en(destino)), destino),  # el Callao cuenta como Lima
                          url=fichas[numero]['url']))
    return filas


# ── Diners Club: hoteles, aerolíneas y agencias. La lista también muestra beneficios vencidos: manda la fecha de cada ficha ──
def leer_diners():
    sitio = 'https://establecimientos.dinersclub.pe/modotravel'
    listas = {sitio: BeautifulSoup(bajar(sitio, 'diners.html'), 'html.parser')}
    # la portada no muestra todo: el resto está en sus filtros por rubro y por ciudad
    for a in listas[sitio].find_all('a', href=re.compile(r'/modotravel/(?:categoria|ciudad)/')):
        if a['href'] not in listas:
            listas[a['href']] = BeautifulSoup(bajar(a['href'], f"diners_{a['href'].rsplit('/', 1)[-1]}.html"), 'html.parser')
    enlaces = {}
    for lista, soup in listas.items():
        region = regiones_en(lista.rsplit('/', 1)[-1]) if '/ciudad/' in lista and 'provincias' not in lista else []
        for a in soup.find_all('a', href=re.compile(r'/modotravel/(?!categoria|ciudad)[\w-]+$')):
            enlaces[a['href']] = enlaces.get(a['href']) or ''.join(region)
    filas, conocidos = [], locales_conocidos()
    for url, region in enlaces.items():
        ficha = BeautifulSoup(bajar(url, f'diners_{url.rsplit("/", 1)[-1]}.html'), 'html.parser')
        nombre, oferta = limpio(ficha.select_one('.bannerDetail__content h5')), limpio(ficha.select_one('.bannerDetail__content--item'))
        legal = limpio(ficha.select_one('.termsDetail__wrapper')).removeprefix('Condiciones').strip(' *')
        if not nombre or not oferta or 'membres' in nombre.lower():
            continue
        local = casar_local(nombre, conocidos)
        cat = ('Hospedaje' if re.search('hotel|resort', nombre, re.I) else 'Transporte' if 'alquiler de veh' in oferta.lower()
               else categoria(f'{nombre} {oferta} {legal[:200]}', 'viajes'))
        lugares = regiones_en(f'{nombre} {legal}') if cat == 'Hospedaje' else []
        desde, vence = vigencia(legal)
        codigos = list(dict.fromkeys(filter(None, [codigo_de(legal), *re.findall(r'["“”]([A-Z][A-Z0-9]{2,})["“”]', oferta)])))
        f = a_fila(oferta, local=local or nombre, medio='Diners Club', programa='Diners Club', detalle=oferta.replace('*', ''),
                   desde=desde, vence=vence, cat=cat, canal='WEB', url=url,
                   dest=(region or (lugares[0] if len(lugares) == 1 else '')) if cat == 'Hospedaje' else '',
                   nota=' '.join(f for f in re.split(r'(?<=\.)\s+', legal) if not RANGO.search(f)),  # la vigencia ya va aparte
                   como=f"Usa el código {' o '.join(codigos)}" if codigos else '')
        if f:
            filas.append(f)
    return filas
