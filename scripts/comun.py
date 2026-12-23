"""Utilidades compartidas: descarga, lectura de precios, fechas, ciudades y categorías, y el armado de cada fila."""
import json
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests

RAIZ = Path(__file__).resolve().parent.parent
DATA = RAIZ / 'data'
DEBUG = RAIZ / 'debug'
LIMA = timezone(timedelta(hours=-5))

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/128.0 Safari/537.36')
CABECERAS = {'User-Agent': UA, 'Accept': 'text/html,application/json;q=0.9,*/*;q=0.8', 'Accept-Language': 'es-PE,es;q=0.9'}


class Bloqueada(RuntimeError):
    """La web no deja entrar a programas automáticos: no es una falla del lector y reintentar no ayuda."""


def hoy_lima():
    return datetime.now(LIMA).date()


def ahora_lima_iso():
    return datetime.now(LIMA).strftime('%Y-%m-%dT%H:%M')


def bajar(url, nombre_debug='', binario=False, intentos=3, params=None, minimo=0, datos=None):
    """Descarga y, si se da un nombre, deja una copia en debug/. `minimo` = bytes que trae la página de verdad (menos es un
    aviso de error); `datos` = lo que se manda cuando la web pide la lista por POST."""
    ultimo = None
    for i in range(intentos):
        try:
            r = requests.request('POST' if datos else 'GET', url, headers=CABECERAS, params=params, json=datos, timeout=40)
            if r.status_code == 403:
                raise Bloqueada(f'{urlsplit(url).netloc} no deja entrar a programas automáticos (403)')
            r.raise_for_status()
            if len(r.content) < minimo:
                raise requests.RequestException(f'página incompleta ({len(r.content)} bytes)')
            r.encoding = r.encoding if r.encoding and r.encoding.lower() != 'iso-8859-1' else 'utf-8'
            if nombre_debug:
                DEBUG.mkdir(exist_ok=True)
                (DEBUG / nombre_debug).write_bytes(r.content if binario else r.text.encode('utf-8'))
            return r.content if binario else r.text
        except requests.RequestException as e:
            ultimo = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f'No se pudo descargar {url}: {ultimo}')


# ── números y fechas ──
# miles con coma, punto o espacio («S/ 1,699», «S/ 1 200»); si no, el número entero de corrido («S/ 1985» no es S/ 198)
PRECIO = re.compile(r'S/\.?\s*(\d{1,3}(?:[.,]\d{3}|\s\d{3}(?!\s*\w))+(?:[.,]\d{1,2})?(?!\d)|\d+(?:[.,]\d{1,2})?)', re.I)
PCT = re.compile(r'(?<![\d.,])(\d{1,2})\s*%')  # «TEA 34.90%» no es un 90 %
MESES = {'enero': 1, 'febrero': 2, 'marzo': 3, 'abril': 4, 'mayo': 5, 'junio': 6, 'julio': 7, 'agosto': 8,
         'septiembre': 9, 'setiembre': 9, 'octubre': 10, 'noviembre': 11, 'diciembre': 12}


def num(s):
    s = s.replace(' ', '').strip('.,')  # «S/ 2.50.» al final de una frase trae el punto pegado
    if ',' in s and '.' in s:
        s = s.replace(',', '') if s.rfind('.') > s.rfind(',') else s.replace('.', '').replace(',', '.')
    elif ',' in s:
        s = s.replace(',', '.') if len(s.split(',')[-1]) <= 2 else s.replace(',', '')
    elif s.count('.') == 1 and len(s.split('.')[-1]) == 3:
        s = s.replace('.', '')
    return round(float(s), 2)


def precios(texto):
    return [num(m) for m in PRECIO.findall(texto)]


def _fin_de_mes(anio, mes):
    return date(anio + mes // 12, mes % 12 + 1, 1) - timedelta(days=1)


MES = '(' + '|'.join(MESES) + ')'
ANIO = r'(?:\s+(?:de\s+|del\s+)?(20\d\d))?'


def fechas(texto, ref=None):
    ref = ref or hoy_lima()
    out = []
    for d, m, a in re.findall(r'\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b', texto):
        a = int(a) + (2000 if len(a) == 2 else 0)
        try:
            out.append(date(a, int(m), int(d)))
        except ValueError:
            pass
    # «del 01 al 31 de diciembre del 2026»: el primer día toma el mes y el año del segundo
    texto = re.sub(r'\b(\d{1,2})(\s+(?:al|hasta(?:\s+el)?|-)\s+\d{1,2}\s+(?:de\s+)?' + MES + ANIO + ')',
                   lambda m: f'{m[1]} de {m[3]}' + (f' de {m[4]}' if m[4] else '') + m[2], texto.lower())
    for coincidencia in re.finditer(r'\b(\d{1,2})\s+(?:de\s+)?' + MES + ANIO, texto):
        d, m, a = coincidencia.groups()
        if not a:  # «del 01 de abril al 31 de mayo del 2026»: el año que sigue en la frase vale para las dos
            sigue = re.search(r'\b(20\d\d)\b', texto[coincidencia.end():coincidencia.end() + 40])
            a = sigue.group(1) if sigue else None
        anio = int(a) if a else ref.year
        try:
            f = date(anio, MESES[m], int(d))
        except ValueError:
            continue
        if not a and f < ref - timedelta(days=180):
            f = date(anio + 1, MESES[m], int(d))
        out.append(f)
    if not out:  # «todos los jueves de octubre del 2026», «hasta abril de 2027»: vale hasta fin de ese mes
        out = [_fin_de_mes(int(a), MESES[m]) for m, a in re.findall(r'\b' + MES + r'\s+(?:de\s+|del\s+)?(20\d\d)\b', texto)]
    if not out:  # «hasta fines de setiembre», sin año: el más cercano a hoy
        for m in re.findall(r'\bhasta\s+(?:fin(?:es|ales)?\s+de\s+)?' + MES + r'\b', texto):
            f = _fin_de_mes(ref.year, MESES[m])
            out.append(f if f >= ref - timedelta(days=180) else _fin_de_mes(ref.year + 1, MESES[m]))
    return sorted(set(out))


_FECHA = r'\d{1,2}(?:/\d{1,2}/\d{2,4}|\s+(?:de\s+)?(?:' + '|'.join(MESES) + r')(?:\s+(?:de\s+|del\s+)?20\d\d)?)?'
RANGO = re.compile(r'\b(?:del?|desde(?:\s+el)?)\s*:?\s*(' + _FECHA + r'\s+(?:al?|hasta(?:\s+el)?)\s+' + _FECHA + ')', re.I)


def vigencia(texto, ref=None):
    """(desde, vence) en ISO. Manda el primer «del X al Y»; si no hay rango, la última fecha es el cierre."""
    for m in RANGO.finditer(texto):
        fs = fechas(m.group(1), ref)
        if len(fs) == 2:
            return fs[0].isoformat(), fs[1].isoformat()
    fs = fechas(texto, ref)
    if len(fs) == 1 and re.search(r'\b(?:a\s+partir\s+del?|desde\s+el)\s+\d', texto, re.I):
        return fs[0].isoformat(), ''  # «a partir del 17 de noviembre» dice cuándo empieza, no cuándo termina
    return (fs[0].isoformat() if len(fs) > 1 else ''), (fs[-1].isoformat() if fs else '')


DIA = r'(lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bados?|domingos?)'
NUM_DIA = {'domingo': 0, 'lunes': 1, 'martes': 2, 'miercoles': 3, 'jueves': 4, 'viernes': 5, 'sabado': 6}
DIA_A_DIA = re.compile(r'\b' + DIA + r'\s+al?\s+' + DIA + r'\b')


def _num_dia(d):
    d = unicodedata.normalize('NFKD', d.lower()).encode('ascii', 'ignore').decode()
    return NUM_DIA[d[:-1] if d in ('sabados', 'domingos') else d]


def dias_validos(texto):
    """Días en que vale la promo (0 = domingo; [] = todos): «de lunes a viernes», «los jueves», «sábados y domingos»."""
    t, dias, menos = texto.lower(), set(), set()

    def negado(pos):  # «no aplica feriados, sábados ni domingos»: se mira desde donde empieza la frase
        frase = re.split(r'[.;/·\n(]|,\s*(?=v[aá]lid)', t[:pos])[-1]
        return re.search(r'\b(?:no|excepto|salvo)\b', frase)

    for m in DIA_A_DIA.finditer(t):
        if not negado(m.start()):
            a, b = _num_dia(m.group(1)), _num_dia(m.group(2))
            dias |= {(a + i) % 7 for i in range((b - a) % 7 + 1)}
    t = DIA_A_DIA.sub(lambda m: ' ' * len(m.group(0)), t)
    # «lunes 5 al domingo 11» son fechas, no días; «Sábado 10% de dscto» sí es un día
    for m in re.finditer(r'\b' + DIA + r'\b(?!\s+\d{1,2}\b(?!\s*%))', t):
        (menos if negado(m.start()) else dias).add(_num_dia(m.group(1)))
    dias = dias or (set(range(7)) - menos if menos else set())  # «No aplica los domingos» = todos los demás
    return sorted(dias) if len(dias) < 7 else []


def norm(s):
    s = re.sub(r"['’`´]", '', s)
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def locales_conocidos():
    return json.loads((DATA / 'locales.json').read_text(encoding='utf-8'))


# cómo escribe alguna web el nombre de un local que el catálogo ya tiene con otro nombre
ALIAS = {'Fridays': 'TGI Fridays', 'ChinaWok': 'China Wok', 'Limagas': 'Lima Gas', 'Mr Sushi': 'Mr. Sushi',
         'Pedidos Ya': 'PedidosYa', 'Red bus': 'redBus', 'BK Personal': 'Burger King'}


def casar_local(texto, conocidos):
    """Devuelve el nombre del local tal como está en el catálogo si aparece en el texto."""
    t = ' ' + norm(texto) + ' '
    mejor = None
    for nombre in [*conocidos, *ALIAS]:
        n = norm(nombre)
        if n and (' ' + n + ' ') in t and (not mejor or len(n) > len(norm(mejor))):
            mejor = nombre
    return ALIAS.get(mejor, mejor)


MENORES = {'de', 'del', 'la', 'las', 'el', 'los', 'y', 'en', 'al', 'by'}


def bonito(nombre):
    """«villa chicken» o «CAMPO Y SOL S.A.C.» → «Villa Chicken», «Campo y Sol». Si ya mezcla mayúsculas, no se toca."""
    nombre = re.sub(r'\s+(?:s\.?\s?a\.?(?:\s?c\.?)?|e\.?i\.?r\.?l\.?)$', '', ' '.join(nombre.split()), flags=re.I).strip(' -–|.')
    if len(nombre) <= 3 or not (nombre.isupper() or nombre.islower()):
        return nombre
    return ' '.join(p if i and p in MENORES else p.upper() if re.fullmatch('i{2,3}|iv|vi{1,3}', p) else p[:1].upper() + p[1:]
                    for i, p in enumerate(nombre.lower().split()))


def limpio(el):
    """Texto de un elemento HTML en una sola línea («» si no existe)."""
    return ' '.join(el.get_text(' ', strip=True).split()) if el else ''


def recortar(texto, largo):
    texto = ' '.join(texto.split())
    return texto if len(texto) <= largo else texto[:largo - 1].rsplit(' ', 1)[0].rstrip(' ,;·(+') + '…'


# ── dónde vale y a dónde lleva ──
LUGARES = {
    'Amazonas': 'amazonas|chachapoyas|kuelap|gocta', 'Áncash': 'ancash|huaraz|casma|chimbote|huascaran',
    'Apurímac': 'apurimac|abancay', 'Ayacucho': 'ayacucho|huamanga',
    'Arequipa': 'arequipa|colca|mollendo|camana|cayma|yanahuara|cerro colorado|umacollo|lambramani|jlb|paucarpata|porongoche',
    'Cajamarca': 'cajamarca|jaen',
    'Cusco': 'cusco|cuzco|machu ?picchu(?! limeno)|valle sal?grado|ollantaytambo|urubamba|(?:7|siete) colores|humantay|chinchero|'
             'pisac|waqrapukara|choquequirao',
    'Huancavelica': 'huancavelica', 'Huánuco': 'huanuco|tingo maria',
    'Ica': 'ica|paracas|huacachina|chincha|nasca|nazca|ballestas|canon de los perdidos', 'Junín': 'junin|huancayo|satipo|chanchamayo|jauja|tarma',
    'La Libertad': 'la libertad|trujillo|huanchaco', 'Lambayeque': 'lambayeque|chiclayo',
    'Lima': 'lima|limeno|callao|miraflores|san isidro|san borja|san miguel|san luis|san juan de lurigancho|san martin de porres|'
            'barranco|surco|surquillo|lince|la molina|los olivos|jesus maria|magdalena|pueblo libre|brena|comas|ate|rimac|santa anita|'
            'puente piedra|huachipa|villa el salvador|chorrillos|chosica|chaclacayo|cieneguilla|lurin|pachacamac|lunahuana|chancay|'
            'huaral|canta|azpitia|asia|palomino|pueblo de colores|churin|huancaya|vichaycocha|san mateo de otao|pucusana|matias maestro|'
            'baquijano',
    'Loreto': 'loreto|iquitos', 'Madre de Dios': 'madre de dios|puerto maldonado|tambopata', 'Moquegua': 'moquegua|ilo',
    'Pasco': 'pasco|oxapampa|pozuzo|villa rica', 'Piura': 'piura|mancora|talara|vichayito', 'Puno': 'puno|juliaca|titicaca',
    'San Martín': 'san martin(?! de porres)|tarapoto|moyobamba', 'Tacna': 'tacna', 'Tumbes': 'tumbes|punta sal|zorritos',
    'Ucayali': 'ucayali|pucallpa'}
_LUGARES = {region: re.compile(rf'\b(?:{x})\b') for region, x in LUGARES.items()}
EXTRANJERO = re.compile(r'\b(?:dubai|turquia|marruecos|egipto|kenia|tailandia|europa|cartagena|san andres|punta cana|rivi?era maya|'
                        r'cancun|mexico|colombia|ecuador|bolivia|brasil|argentina|chile|panama|cuba|aruba|miami|orlando)\b')
CODIGO = {'Lima': 'Lima', 'Callao': 'Lima', 'Arequipa': 'AQP', 'Cusco': 'Cusco'}


def regiones_en(texto):
    """Regiones del Perú que nombra el texto, de la más mencionada a la menos."""
    t = norm(texto)
    veces = {region: len(x.findall(t)) for region, x in _LUGARES.items()}
    return sorted((r for r in veces if veces[r]), key=lambda r: -veces[r])


def destino_de(texto):
    """A dónde lleva un viaje: una región del Perú, «Extranjero», o «» si no lo dice."""
    return next(iter(regiones_en(texto)), 'Extranjero' if EXTRANJERO.search(norm(texto)) else '')


def ciudad_de(regiones):
    """Lo que filtra la página: «» = todo el Perú, «AQP», «Lima», o varias juntas como «Lima,Otras»."""
    codigos = {CODIGO.get(r, 'Otras') for r in regiones}
    return '' if len(codigos) == 4 else ','.join(sorted(codigos))


# ── categoría de los locales que el catálogo no conoce: gana la primera que calce con el nombre y el detalle ──
COMIDA = [
    ('Sushi', r'makis?|sushi|nikkei|ramen|poke ?bowl'), ('Buffet', r'buffets?|barra libre'), ('Pizza', r'pizz\w+|focacceria'),
    ('Chifa', r'chifa|wantan\w*|chaufa|chijaukay'), ('Hamburguesa', r'hamburguesas?|burgers?'),
    ('Pollo a la brasa', r'pollos?|polleria|brasa'), ('Pollo frito', r'alitas?|nuggets|broaster'),
    ('Carnes y parrilla', r'parr?illas?|carnes?|carniv\w+|steak\w*|asador|costill\w+|anticuchos?|grill|bife'),
    ('Café y dulces', r'cafe\w*|coffee|donuts?|churros?|\w*reposteria|pasteleria|choco\w+|crepes?|boba|panetones?|tortas?'),
    ('Helados', r'helad(?:os?|er\w+)|gelato|barquillos?'), ('Sándwich', r'sandwich\w*|sanguch\w*'),
    ('Criolla', r'crioll\w+|cevich\w*|picanteria|marin[oa]s?|pesquero|puerto'), ('Restobar', r'bar|cocteles|piqueos|rooftop|cervec\w+'),
    ('Tienda', r'vinos?|licor\w*|cervezas?|espumantes?|supermercados?|huevos|detergente|canast\w+|viniteca|tottus|sixpack|chifles'),
    ('Varios', r'carta|gourmet|platos?|restaurantes?|bebidas?|comidas?|almuerzos?|cenas?|menus?|entradas? gratis')]
OTRAS = [
    ('Cine', r'cine\w*|entradas? 2d'), ('Transporte', r'cabify|uber|taxi\w*|indrive|rentcars|hertz|alquiler de (?:autos?|vehiculos?)'),
    ('Combustible', r'gasolina|gasohol|galon|glp|primax|repsol|balon'),
    ('Auto', r'brevete|\w*car ?wash|llantas|\w*baterias?|revision(?:es)? tecnicas?|gruas?|manejo|motors|mantenimiento|autos?|'
             r'camionetas?|faros|motos'),
    ('Mascotas', r'mascotas?|veterinari\w+|\w*pets?|perros?|groomers|spaw'),
    ('Educación', r'cursos?|diplomados?|english|ingles|escuela|isil'),
    ('Vuelos', r'vuelos?(?! en para| interno)|aerolineas?|airlines?|aereos?|aeropuerto|latam|jetsmart|star peru|maletas?|duty free|aelia'),
    ('Buses', r'pasajes?|red ?bus|oltursa|cruz del sur|movil bus|transportes via'), ('Seguro de viaje', r'assist card|viajero'),
    ('Paquetes y tours', r'travel|tours?|viajes la peruana|traslados|yate|sandboard|tubulares|machu ?picchu|despegar|'
                         r'agencia de viajes?|big ?box'),
    ('Hospedaje', r'habitacion\w*|hospedaje|hospedarse|alojamientos?|bungalows?|suites?|\d ?d \d ?n|\d+ noches?|'
                  r'noche (?:para|romantica|de)|hotel(?:es)? .*\bdescuento'),
    ('Belleza y bienestar', r'spa|peluqueria|barb\w+|manicure|pedicure|cejas|pestanas|depil\w+|masajes?|botox|podolog\w+|lipo\w*|'
                            r'papada|estilistas?|facial\w*|estetic\w+|laser|gimnasio|gym|fit|world light|beauty|aramis ?kids'),
    ('Piel y belleza', r'\w*perfum(?:es?|ist|eri)\w*|maquillaje|derm\w+|cosmetic\w*|bath body|victorias? secret|probela'),
    ('Botica y medicinas', r'farmacias?|boticas?|vacunas?|\w*laboratorio|\w*clinicas?|medic\w+|\w*optic[oa]s?|lunas|lentes|monturas|'
                           r'odontolog\w+|dental|oidos|salud'),
    ('Shows y circo', r'circo|conciertos?|teatr\w+|show|fiesta|ano nuevo|villa navidena|folklore|papa noel'),
    ('Parques y juegos', r'\w*parks?|parques?|pool|piscinas?|toboganes|infla\w+|jueg\w+|\w*kart\w*|bowling|jump|diver\w+|pulseras?|'
                         r'brazaletes?|escape|enjoy|small place|pelotas|futbol|realidad virtual|rooms|jungle|full day'),
    ('Shows y circo', r'entradas'),
    ('Joyas y accesorios', r'joy(?:as?|eria)|anillos?|carteras|bolsos|relojes'), ('Calzado', r'calzado|zapat\w+|shoes|hush puppies|bata'),
    ('Deportivo', r'deportiv\w+|athletic|triathlon|adidas|nike|run'),
    ('Ropa y vestuario', r'ropa|vestidos?|prendas?|moda|textil|jeans|polos'),
    ('Hogar y regalos', r'flores|florer\w+|rosas|rosatel|tulipanes|regalos?|hogar|muebles|alfombras?|colchon\w*|electro\w*|'
                        r'ceramico|cassinelli|jugue\w+|toy|refrigeradoras?|celular\w*|botellas|tintas')]
# lo que dice la propia fuente sirve cuando el nombre no alcanza
PISTAS = {'restaurantes': 'Varios', 'entretenimiento': 'Parques y juegos', 'viajes': 'Paquetes y tours', 'salud': 'Botica y medicinas',
          'bienestar': 'Belleza y bienestar', 'belleza': 'Belleza y bienestar', 'cuidado personal': 'Belleza y bienestar',
          'moda': 'Ropa y vestuario', 'moda y calzado': 'Ropa y vestuario', 'hogar y servicios': 'Hogar y regalos',
          'shopping': 'Compras', 'productos': 'Compras'}
UN_DIA = ('Tours de un día', r'(?:full|half) ?day|medio dia')
CAT_VIAJES = {'Vuelos', 'Buses', 'Seguro de viaje', 'Paquetes y tours', 'Tours de un día', 'Hospedaje'}


def categoria(texto, pista=''):
    t, pista = norm(texto), norm(pista)
    tabla = {'restaurantes': COMIDA, 'viajes': [UN_DIA] + [x for x in OTRAS if x[0] in CAT_VIAJES]}.get(pista, OTRAS + COMIDA)
    return next((c for c, x in tabla if re.search(rf'\b(?:{x})\b', t)), PISTAS.get(pista, 'Otros'))


# estos nombres también son palabras comunes: «Casa Tambo» y «Tambo II Hotel Campestre» no son la tienda Tambo
AMBIGUOS = {'Tambo', 'Metro', 'Manta', 'Alfa', 'Patria', 'Tinta', 'Ava', 'Tous', 'Posho', 'Fulana'}


def reconocer(nombre, detalle='', pista=''):
    """(local, categoría): el nombre del catálogo si ya lo conoce; si no, el de la web con una categoría deducida."""
    conocido = casar_local(nombre, locales_conocidos())
    if conocido in AMBIGUOS and not (norm(nombre).startswith(norm(conocido)) and len(conocido) > len(nombre) * 0.3):
        conocido = None
    return (conocido, '') if conocido else (bonito(nombre), categoria(f'{nombre} {detalle}', pista))


# ── qué ofrece un texto ──
_S = r'S/\.?\s*(\d[\d.,]*)'
_DSCTO = r'(?:de\s+)?(?:descuento|dscto|dsct|desct|dcto|dto|off)\b'
REGULAR = re.compile(r'(?:antes|regular|normal|referencial|precio\s+de\s+lista|valor)\D{0,15}' + _S, re.I)
STOCK = re.compile(r'stock[^\d]{0,25}(\d[\d .,]*)', re.I)
# «máx. 2 por día»: los topes por semana, por canasta o por mes no son un máximo diario
MAXIMO = re.compile(r'm[aá]x(?:imo)?\.?\s*(?:de\s+)?(\d{1,2})\b(?![.,]?\d)(?![^.·]{0,40}(?:semana|canasta|mes|mesa))', re.I)
# «por compras desde S/500», «monto mínimo de consumo de S/50»: es el mínimo para acceder, no el precio
MIN_COMPRA = re.compile(r'(?:compras?|comprando|consumos?)\s+(?:desde|mayores\s+(?:a|de)|m[ií]nim[oa]s?\s+de)\s+' + _S + '|'
                        r'por\s+compras?\b[^.]{0,90}?\bdesde\s+' + _S + '|'
                        r'm[ií]nim[oa]\s+de\s+(?:compra|consumo)\s*(?:de|:)?\s*' + _S, re.I)
TOPE = re.compile(r'(?:descuento\s+m[aá]ximo|m[aá]ximo|tope(?:\s+m[aá]ximo)?)\s*(?:de\s+|:\s*)?' + _S, re.I)  # «máximo S/60 de descuento»
AGREGADO = re.compile(r'\+\s*' + _S, re.I)  # «(+S/6 agrega 3 palitos)» es un extra opcional
MONTO = re.compile(_S + r'\s*' + _DSCTO + r'|(?:devolvemos|devuelven?|ahorras?)\s+' + _S, re.I)
PAGA = re.compile(r'\bpaga\s+' + _S, re.I)
JUEGA = re.compile(r'\bjuega\s+(?:con\s+)?(?:S/\.?\s*)?(\d[\d.,]*)(\s*extra)?', re.I)
SOBRE_PRECIO = re.compile(r'\+\s*\d{1,2}\s*%|%[^.]{0,25}\badicional', re.I)  # «canastas desde S/59.90 + 10% adicional»
SIN_CIFRA = re.compile(r'(?:recib|gan|llev)\w*\s+hasta\s+S/|cuotas?\s+sin\s+inter[eé]s|\bgratis\b', re.I)


def limites_de(texto):
    """{'min': compra mínima, 'tope': descuento máximo}, lo que diga el texto."""
    minimos = [num(next(filter(None, m))) for m in MIN_COMPRA.findall(texto)]
    topes = [num(x) for x in TOPE.findall(texto)]
    return {k: v[0] for k, v in (('min', minimos), ('tope', topes)) if v}


def leer_oferta(texto):
    """(tipo, valor, regular, límites) o None. Todo número sale literal del texto."""
    limites = limites_de(texto)
    texto = AGREGADO.sub(' ', TOPE.sub(' ', MIN_COMPRA.sub(' ', texto)))
    paga, juega = PAGA.search(texto), JUEGA.search(texto)
    if paga and juega:
        a, b = num(paga.group(1)), num(juega.group(1))
        return 'precio', a, a + b if juega.group(2) else b, limites
    if re.search(r'\b2\s*x\s*1\b', texto, re.I):
        return '2x1', 0, 0, limites
    regulares = [num(x) for x in REGULAR.findall(texto)]
    pct = [int(x) for x in PCT.findall(texto)]
    monto = MONTO.search(texto)
    if monto and not regulares:
        return 'monto', num(monto.group(1) or monto.group(2)), 0, limites
    ps = [p for p in precios(texto) if p not in regulares]
    desde = [num(x) for x in re.findall(r'desde\s+' + _S, texto, re.I)]
    if pct and re.search(r'\b(?:2d[oa]|segund[oa])\b', texto, re.I):
        return 'variable', 0, 0, limites  # «50 % en el 2do» no es 50 % de lo que gastas
    if pct and ps and set(ps) <= set(desde):  # «30% de descuento en web desde S/130»: el % es la promo y S/130 el mínimo
        return 'porcentaje', max(pct), 0, {'min': min(ps), **limites}
    if ps and not (pct and SOBRE_PRECIO.search(texto)) and not re.search(r'hasta\s+S/', texto, re.I):
        valor, regular = min(ps), regulares[0] if regulares else max(ps)
        if 0 < valor <= 20000:
            return 'precio', valor, regular if regular > valor else 0, limites
    if pct:
        return 'porcentaje', max(pct), 0, limites
    return ('variable', 0, 0, limites) if SIN_CIFRA.search(texto) else None


def codigo_de(texto):
    """«Ingresa el código CENCOSUD20» → CENCOSUD20."""
    m = re.search(r'(?:c[oó]digo|cup[oó]n)\b(?:\s+(?:de|del|promocional|descuento))*[\s:“"”]*([A-Z][A-Z0-9]{3,})\b', texto)
    return m.group(1) if m else ''


# ── filas del catálogo ──
def fila(local, medio, programa, detalle, tipo, valor=0, regular=0, desde='', vence='', nota='', **extras):
    e = {'conf': 'of', **{k: v for k, v in extras.items() if v}}
    return [local, medio, tipo, valor, regular if tipo == 'precio' and regular > valor else 0, desde, vence,
            recortar(detalle, 140), recortar(nota, 200), programa, e]


def a_fila(texto, *, local, medio, programa, detalle, nota='', **extras):
    """Convierte el texto de una promo en una fila, o None si no dice qué ofrece."""
    oferta = leer_oferta(texto)
    if not oferta:
        return None
    tipo, valor, regular, limites = oferta
    desde, vence = vigencia(texto)
    stock, maximo = STOCK.search(texto), MAXIMO.search(texto)
    e = {**limites, 'dias': dias_validos(texto), 'stock': int(re.sub(r'\D', '', stock.group(1)) or 0) if stock else 0,
         'max': int(maximo.group(1)) if maximo else 0, **extras}
    return fila(local, medio, programa, detalle, tipo, valor, regular, e.pop('desde', desde), e.pop('vence', vence), nota, **e)


def guardar_json(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding='utf-8')


def leer_json(ruta, defecto=None):
    try:
        return json.loads(ruta.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return defecto


DIAS_FICHA, DIAS_FICHA_VENCIDA = 30, 3


def fichas_guardadas(archivo, claves, leer, vence, hilos=1):
    """{clave: ficha} de las ofertas que tienen su detalle en otra página. Se guardan en data/ para abrir solo las nuevas.

    Una ficha se vuelve a leer al mes, o a los 3 días si dice que la oferta ya venció: muchas se renuevan ahí mismo."""
    ruta, hoy = DATA / archivo, hoy_lima()
    antes = leer_json(ruta, {})
    fichas = {c: antes[c] for c in claves if c in antes}

    def toca(clave):
        if clave not in fichas:
            return True
        vencida = '' < vence(fichas[clave]) < hoy.isoformat()
        return (hoy - date.fromisoformat(fichas[clave]['leida'])).days >= (DIAS_FICHA_VENCIDA if vencida else DIAS_FICHA)

    def abrir(clave):
        try:
            fichas[clave] = {'leida': hoy.isoformat(), **leer(clave)}
        except Bloqueada:
            raise
        except RuntimeError as e:  # si una no abre, queda la que había o se deja para la próxima lectura
            print(f'  ficha sin leer: {e}')

    try:
        with ThreadPoolExecutor(hilos) as grupo:
            list(grupo.map(abrir, [c for c in claves if toca(c)]))
    finally:
        guardar_json(ruta, dict(sorted(fichas.items())))
    return fichas
