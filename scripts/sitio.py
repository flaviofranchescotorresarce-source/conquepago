"""Arma lo que rodea a la herramienta: guías, páginas legales, sitemap, robots, ads.txt y lo que ven los buscadores.

Todo lo configurable está en web/sitio.json:
  url             dirección pública de la página (cámbiala cuando tengas dominio propio)
  correo          correo de contacto; mientras esté vacío, la página de contacto no se publica
  adsense         tu código de editor, «ca-pub-…»; vacío = no se carga nada de Google
  bloque_anuncio  número del bloque de anuncios; vacío = no se dibujan espacios de publicidad
  afiliados       {"dominio": "https://red.com/clic?url={url}"}: los enlaces a esa tienda pasan por tu enlace de afiliado
"""
import json
import re
import shutil
from collections import Counter, defaultdict
from datetime import date
from html import escape
from urllib.parse import quote, urlsplit

from comun import RAIZ, hoy_lima, leer_json

WEB = RAIZ / 'web'
SEMANA = [(1, 'Lunes'), (2, 'Martes'), (3, 'Miércoles'), (4, 'Jueves'), (5, 'Viernes'), (6, 'Sábado'), (0, 'Domingo')]
MESES = 'ene feb mar abr may jun jul ago set oct nov dic'.split()
VIAJES = ('Vuelos', 'Paquetes y tours', 'Tours de un día', 'Hospedaje', 'Buses', 'Seguro de viaje')
# Google muestra menos anuncios en las páginas que promocionan alcohol: esas promos siguen en la herramienta, pero no se destacan
ALCOHOL = re.compile(r'\b(?:cervezas?|vinos?|licor(?:es)?|piscos?|whisky|ron|tragos?|cocte?les|c[oó]cteles|chilcanos?|espumantes?|sixpack)\b', re.I)
PORTADA = 24  # tarjetas que van escritas en la portada


# ── configuración y datos que ya viven en web/index.html ──
def configuracion():
    c = {'url': '', 'correo': '', 'adsense': '', 'bloque_anuncio': '', 'afiliados': {}, **leer_json(WEB / 'sitio.json', {})}
    c['url'] = c['url'].rstrip('/') + '/'
    if c['adsense'] and not re.fullmatch(r'ca-pub-\d{16}', c['adsense']):
        raise SystemExit(f'web/sitio.json: «adsense» debe ser ca-pub- y 16 números, no «{c["adsense"]}»')
    return c


def tablas(html):
    """Los programas y la categoría de cada local se escriben una sola vez, en la página."""
    programas = {k: {'nom': n, 'tipo': t, 'via': v} for k, n, t, v in
                 re.findall(r"^ '([^']+)':\{nom:'([^']+)',tipo:'([^']+)',url:'[^']*',via:'([^']*)'", html, re.M)}
    locales = {k: (c, ciudad) for k, c, ciudad in re.findall(r"^ '([^']+)':\{cat:'([^']+)'(?:,ciudad:'([^']+)')?", html, re.M)}
    return programas, locales


class Promo:
    def __init__(self, r, programas, locales):
        e = r[10] or {}
        cat, ciudad = locales.get(r[0], ('', ''))
        self.local, self.tipo, self.valor, self.regular = r[0], r[2], r[3], r[4]
        self.desde, self.vence, self.detalle, self.nota, self.banco = r[5], r[6], r[7], r[8], r[9]
        self.cat, self.dias, self.tope, self.min = e.get('cat') or cat, e.get('dias') or [], e.get('tope') or 0, e.get('min') or 0
        self.ciudades = [c for c in (e.get('ciudad') or ciudad).split(',') if c]
        self.usd, self.prod, self.url = e.get('mon') == 'USD', bool(e.get('prod')), e.get('url') or ''
        p = programas.get(r[9], {})
        self.programa, self.clase, self.via = p.get('nom', r[9]), p.get('tipo', 'Banco'), p.get('via', '')

    def vigente(self, hoy):
        return (not self.desde or self.desde <= hoy) and (not self.vence or self.vence >= hoy)

    @property
    def pct(self):
        if self.tipo in ('porcentaje', 'cashback'):
            return self.valor
        if self.tipo == '2x1':
            return 50
        return (self.regular - self.valor) / self.regular * 100 if self.tipo == 'precio' and self.regular > 0 else None

    @property
    def precio(self):
        return ('US$ ' if self.usd else 'S/ ') + f'{self.valor:.2f}'

    @property
    def beneficio(self):
        """Lo que va resaltado: el precio si lo hay; si no, el descuento."""
        return {'precio': self.precio, 'porcentaje': f'{self.valor:g}%', 'cashback': f'{self.valor:g}% de cashback',
                'monto': f'− S/ {self.valor:g}', '2x1': '2x1'}.get(self.tipo, 'ver condiciones')


def fecha(iso, con_anio=True):
    a, m, d = map(int, iso[:10].split('-'))
    return f'{d}\u00a0{MESES[m - 1]}' + (f'\u00a0{a}' if con_anio else '')


def enlace(url, afiliados):
    """Devuelve la dirección y su rel. Si la tienda está en «afiliados», pasa por ese enlace y se declara como patrocinado."""
    dominio = urlsplit(url).netloc.lower()
    for tienda, plantilla in afiliados.items():
        if dominio == tienda or dominio.endswith('.' + tienda):
            return plantilla.replace('{url}', quote(url, safe='')), 'sponsored noopener'
    return url, 'noopener'


# ── bloques con datos del día para las guías ──
class Bloques:
    def __init__(self, promos, tc, conf):
        self.v, self.tc, self.conf = promos, tc, conf

    def _tienda(self, p):
        if not p.url.startswith('http'):
            return escape(p.local)
        url, rel = enlace(p.url, self.conf['afiliados'])
        return f'<a href="{escape(url)}" target="_blank" rel="{rel}">{escape(p.local)}</a>'

    def _tabla(self, cabeceras, filas, vacio='Hoy no hay nada que mostrar aquí.'):
        if not filas:
            return f'<p class="nota">{vacio}</p>'
        cab = ''.join(f'<th scope="col">{c}</th>' for c in cabeceras)
        return ('<div class="tabla"><table><thead><tr>' + cab + '</tr></thead><tbody>' +
                ''.join('<tr>' + ''.join(f'<td>{c}</td>' for c in f) + '</tr>' for f in filas) + '</tbody></table></div>')

    def topes(self):
        ps = [p for p in self.v if p.tipo == 'porcentaje' and p.tope and p.valor]
        ps.sort(key=lambda p: p.tope / p.valor)
        return self._tabla(['Local', 'Con qué', 'Descuento', 'Tope', 'Rinde hasta gastar'],
                           [[self._tienda(p), escape(p.programa), f'{p.valor:g}%', f'S/ {p.tope:g}',
                             f'<b>S/ {p.tope / p.valor * 100:,.0f}</b>' + (f' (mínimo S/ {p.min:g})' if p.min else '')] for p in ps[:12]],
                           'Hoy ninguna promo del catálogo publica un tope.')

    def _de_un_dia(self, d):
        """Las que solo valen hasta tres días por semana. La misma promo en varias ciudades cuenta una vez."""
        unicas = {}
        for p in self.v:
            if p.dias and len(p.dias) <= 3 and d in p.dias and p.clase != 'Cuponera' and p.cat not in VIAJES and not ALCOHOL.search(p.detalle):
                gourmet = p.local.startswith('Miércoles Gourmet')
                nombre, que = ('Miércoles Gourmet', f'{p.valor:g}% en restaurantes de varias ciudades') if gourmet else (p.local, p.detalle)
                unicas.setdefault((nombre, p.programa, que), (nombre, que, p))
        return sorted(unicas.values(), key=lambda x: -(x[2].pct or 0))

    def dias(self):
        filas = []
        for d, nombre in SEMANA:
            ps = self._de_un_dia(d)
            uno_por_local = list({n: (n, que, p) for n, que, p in reversed(ps)}.values())[::-1][:4]
            texto = '<br>'.join(f'<b>{escape(n)}</b>: {escape(que)} <span class="con">{escape(p.programa)}</span>' for n, que, p in uno_por_local)
            filas.append([f'<b>{nombre}</b><br><span class="con">{len(ps)} en total</span>', texto or 'Nada exclusivo de este día'])
        return self._tabla(['Día', 'Lo más fuerte'], filas)

    def dia_fuerte(self):
        n = {nombre.lower(): len(self._de_un_dia(d)) for d, nombre in SEMANA}
        mas = max(n.values())
        ganan = [f'<b>{dia}</b>' for dia, cuantas in n.items() if cuantas == mas]
        if len(ganan) == 1:
            return f'Con el catálogo de hoy, el día con más promos propias es el {ganan[0]}: tiene {mas}.'
        return f'Con el catálogo de hoy empatan {", ".join(ganan[:-1])} y {ganan[-1]}, con {mas} promos propias cada uno.'

    def _vuelos(self, ciudad):
        rutas = defaultdict(dict)
        for p in self.v:
            if p.cat == 'Vuelos' and '→' in p.detalle and p.ciudades == [ciudad]:
                rutas[p.detalle][p.local] = p
        soles = lambda p: p.valor * self.tc if p.usd else p.valor  # noqa: E731
        orden = sorted(rutas.items(), key=lambda x: min(map(soles, x[1].values())))

        def celda(p):
            if not p:
                return '—'
            en_soles = f' <span class="con">≈\u00a0S/\u00a0{soles(p):.0f}</span>' if p.usd else ''
            return f'<b>{p.precio}</b>{en_soles}<br><span class="con">{escape(p.nota.split(" · ")[0].lower())}</span>'
        return self._tabla(['Ruta', 'JetSMART', 'SKY'],
                           [[escape(r), celda(ps.get('JetSMART')), celda(ps.get('SKY Airline'))] for r, ps in orden[:8]],
                           'Hoy las aerolíneas no publicaron tarifas desde aquí.')

    def vuelos_aqp(self):
        return self._vuelos('AQP')

    def vuelos_lima(self):
        return self._vuelos('Lima')

    def vuelos_cusco(self):
        return self._vuelos('Cusco')

    def arequipa(self):
        grupos = defaultdict(list)
        for p in self.v:
            if p.ciudades == ['AQP'] and p.cat != 'Vuelos':
                grupos[p.programa].append(p)
        partes = []
        for programa, ps in sorted(grupos.items(), key=lambda g: -len(g[1])):
            ps.sort(key=lambda p: (-(p.pct or 0), p.local))
            partes.append(f'<h3>{escape(programa)}</h3>' + self._tabla(['Local', 'Qué da', 'Hasta'], [
                [self._tienda(p), escape(p.detalle), fecha(p.vence) if p.vence else 'sin fecha'] for p in ps]))
        return ''.join(partes) or '<p class="nota">Hoy no hay promos exclusivas de Arequipa.</p>'

    def cupones(self):
        # solo Cuponidad publica los días de cada cupón en su lista; de Cuponatic no se puede saber sin abrir uno por uno
        c = [p for p in self.v if p.banco == 'Cuponidad']
        if not c:
            return '<p class="nota">Hoy no se pudo leer Cuponidad.</p>'
        parte = lambda f: f'{sum(map(f, c)) / len(c) * 100:.0f}%'  # noqa: E731
        return self._tabla(['Cupones de Cuponidad', 'Hoy'], [
            ['Cupones revisados', f'<b>{len(c)}</b>'],
            ['No valen todos los días de la semana', f'<b>{parte(lambda p: bool(p.dias))}</b>'],
            ['Avisan que no valen en feriados', f'<b>{parte(lambda p: "feriado" in p.nota.lower())}</b>'],
            ['Son solo para Lima', f'<b>{parte(lambda p: p.ciudades == ["Lima"])}</b>']])

    def programas(self):
        grupos = defaultdict(list)
        for p in self.v:
            if p.clase in ('Banco', 'Billetera'):
                grupos[p.programa].append(p)
        filas = []
        for nombre, ps in sorted(grupos.items(), key=lambda g: -len(g[1])):
            cats = [c for c, _ in Counter(p.cat for p in ps if p.cat and p.cat not in ('Varios', 'Otros', 'Compras')).most_common(3)]
            con_dia = sum(bool(p.dias) for p in ps) / len(ps) * 100
            filas.append([f'<b>{escape(nombre)}</b>', str(len(ps)), escape(', '.join(cats).lower() or 'variado'), f'{con_dia:.0f}%'])
        return self._tabla(['Programa', 'Promos hoy', 'Dónde tiene más', 'Con día fijo'], filas)

    def fuentes(self):
        n = Counter(p.programa for p in self.v)
        return self._tabla(['De dónde', 'Promos hoy'], [[escape(k), str(v)] for k, v in n.most_common()])


# ── páginas ──
def _leer_pagina(ruta):
    """Cada página empieza con un comentario «clave: valor» y sigue con su HTML."""
    cabecera, cuerpo = re.match(r'<!--\n(.*?)\n-->\n(.*)', ruta.read_text('utf-8'), re.S).groups()
    p = dict(linea.split(': ', 1) for linea in cabecera.split('\n'))
    p['cuerpo'] = cuerpo
    return p


def _json_ld(datos):
    return '<script type="application/ld+json">' + json.dumps(datos, ensure_ascii=False).replace('<', '\\u003c') + '</script>'


def cabeza(conf, ruta, raiz, titulo, descripcion, tipo='website', anuncios=False, indexar=True):
    url = conf['url'] + ruta
    t, d = escape(titulo), escape(descripcion)
    L = [f'<meta name="description" content="{d}">',
         f'<link rel="canonical" href="{escape(url)}">' if indexar else '<meta name="robots" content="noindex">',
         f'<link rel="icon" href="{escape(raiz)}favicon.svg" type="image/svg+xml">',
         f'<meta property="og:type" content="{tipo}"><meta property="og:locale" content="es_PE">',
         '<meta property="og:site_name" content="¿Con qué pago?">',
         f'<meta property="og:title" content="{t}"><meta property="og:description" content="{d}">',
         f'<meta property="og:url" content="{escape(url)}"><meta property="og:image" content="{escape(conf["url"])}og.png">',
         '<meta name="twitter:card" content="summary_large_image">']
    if conf['adsense']:
        L.append(f'<meta name="google-adsense-account" content="{conf["adsense"]}">')
        if anuncios:
            L.append('<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client='
                     f'{conf["adsense"]}" crossorigin="anonymous"></script>')
    return '\n'.join(L)


def anuncio(conf):
    """El rótulo «Publicidad» es a propósito: aquí un anuncio se puede confundir con una promo del catálogo."""
    if not conf['adsense'] or not conf['bloque_anuncio']:
        return ''
    return (f'<aside class="anuncio" aria-label="Publicidad"><span>Publicidad</span><ins class="adsbygoogle" style="display:block" '
            f'data-ad-client="{conf["adsense"]}" data-ad-slot="{escape(conf["bloque_anuncio"])}" data-ad-format="auto" '
            'data-full-width-responsive="true"></ins><script>(adsbygoogle=window.adsbygoogle||[]).push({});</script></aside>')


def pie(conf, raiz):
    enlaces = [('', 'Promos de hoy'), ('guias/', 'Guías'), ('como-funciona/', 'Cómo funciona')]
    enlaces += [('contacto/', 'Contacto')] if conf['correo'] else []
    enlaces += [('privacidad/', 'Privacidad'), ('aviso-legal/', 'Aviso legal')]
    afiliado = ' Algunos enlaces son de afiliado: si compras por ahí, la tienda nos paga una comisión y a ti te cuesta lo mismo.' if conf['afiliados'] else ''
    return ('<footer class="pie"><div class="wrap"><nav aria-label="Páginas del sitio">' +
            ''.join(f'<a href="{raiz}{r}">{t}</a>' for r, t in enlaces) +
            '</nav><p>Página independiente. No pertenece a ningún banco, billetera ni tienda, y las marcas son de sus dueños. '
            f'Los precios son referenciales: confirma siempre en la fuente antes de pagar.{afiliado}</p></div></footer>')


def tarjetas(promos, hoy, conf):
    """Las primeras promos van escritas en el HTML: las ven los buscadores y quien tenga una conexión lenta. La página las reemplaza
    por las suyas apenas carga."""
    dia = (date.fromisoformat(hoy).weekday() + 1) % 7
    ps = [p for p in promos if (not p.dias or dia in p.dias) and p.pct is not None and not p.prod and p.cat not in VIAJES and p.url
          and not ALCOHOL.search(p.detalle)]
    ps.sort(key=lambda p: -p.pct)
    L = []
    for p in ps[:PORTADA]:
        url, rel = enlace(p.url, conf['afiliados'])
        antes = f'<s>S/ {p.regular:.2f}</s>' if p.tipo == 'precio' and p.regular else ''
        L.append(f'<a class="pc" href="{escape(url)}" target="_blank" rel="{rel}"><div class="pc-top"><span class="pc-off">{p.pct:.0f}% OFF</span>'
                 f'<span class="pc-banco">{escape(p.programa)}</span></div><div class="pc-loc">{escape(p.local)}</div>'
                 f'<div class="pc-det">{escape(p.detalle)}</div><div class="pc-precio"><b>{escape(p.beneficio)}</b>{antes}</div></a>')
    return ''.join(L)


def lista_guias(guias, raiz):
    return '<div class="guias">' + ''.join(
        f'<a href="{raiz}{g["ruta"]}"><b>{escape(g["corto"])}</b><span>{escape(g["descripcion"])}</span></a>' for g in guias) + '</div>'


def armar_sitio(datos, destino):
    conf, hoy = configuracion(), hoy_lima().isoformat()
    portada = (WEB / 'index.html').read_text('utf-8')
    programas, locales = tablas(portada)
    promos = [p for p in (Promo(r, programas, locales) for r in datos['filas']) if p.vigente(hoy)]
    bloques = Bloques(promos, datos['tc'] or 3.5, conf)

    paginas = [_leer_pagina(f) for f in sorted(WEB.glob('paginas/**/*.html'))]
    paginas = [p for p in paginas if conf['correo'] or p['ruta'] != 'contacto/']
    guias = sorted((p for p in paginas if p['tipo'] == 'guia'), key=lambda p: int(p['orden']))
    plantilla = (WEB / 'plantilla.html').read_text('utf-8')
    # «actualizado» es la hora en que se armó la página; lo que le importa al visitante es cuándo se leyeron las fuentes
    lectura = max([f['leido'] for f in datos['estado'].values() if f.get('leido')] or [datos['actualizado']])
    leido = f'{fecha(lectura)}, {lectura[11:16]}'

    for p in paginas:
        # la página de error se puede abrir desde cualquier dirección: sus enlaces van completos
        error = p['ruta'] == '404.html'
        raiz = conf['url'] if error else '../' * p['ruta'].count('/')
        guia = p['tipo'] == 'guia'
        cuerpo = re.sub(r'\{\{datos (\w+)\}\}', lambda m: getattr(bloques, m[1])(), p['cuerpo'])
        for clave, valor in {'raiz': raiz, 'correo': escape(conf['correo']), 'anuncio': anuncio(conf), 'leido': leido, 'n': f'{len(promos):,}',
                             'guias': lista_guias(guias, raiz)}.items():
            cuerpo = cuerpo.replace('{{' + clave + '}}', valor)
        cuerpo = re.sub(r'\{\{si (\w+)\}\}(.*?)\{\{fin\}\}', lambda m: m[2] if conf[m[1]] else '', cuerpo, flags=re.S)
        cabecera = cabeza(conf, p['ruta'], raiz, p['titulo'], p['descripcion'], 'article' if guia else 'website', guia, not error)
        if guia:
            cabecera += _json_ld({'@context': 'https://schema.org', '@type': 'Article', 'headline': p['titulo'], 'description': p['descripcion'],
                                  'inLanguage': 'es-PE', 'datePublished': p['fecha'], 'dateModified': lectura[:10],
                                  'image': conf['url'] + 'og.png', 'mainEntityOfPage': conf['url'] + p['ruta'],
                                  'author': {'@type': 'Organization', 'name': '¿Con qué pago?', 'url': conf['url']}})
        meta = f'<p class="meta">Publicada el {fecha(p["fecha"])} · tablas con los datos del {leido}</p>' if guia else ''
        otras = f'<h2>Sigue con</h2>{lista_guias([g for g in guias if g is not p][:3], raiz)}' if guia else ''
        html = plantilla
        for clave, valor in {'titulo': escape(p['titulo']), 'cabeza': cabecera, 'raiz': raiz, 'h1': escape(p['h1']), 'meta': meta,
                             'cuerpo': cuerpo + otras, 'pie': pie(conf, raiz)}.items():
            html = html.replace('{{' + clave + '}}', valor)
        salida = destino / (p['ruta'] if error else p['ruta'] + 'index.html')
        salida.parent.mkdir(parents=True, exist_ok=True)
        salida.write_text(html, 'utf-8')

    titulo = re.search(r'<title>(.*?)</title>', portada)[1]
    descripcion = ('Antes de pagar, mira aquí. Junta las promos de hoy de Yape, Plin, Sip, bancos, cupones y aerolíneas y te dice con cuál '
                   'pagas menos. Gratis y sin registro.')
    ld = _json_ld({'@context': 'https://schema.org', '@type': 'WebSite', 'name': '¿Con qué pago?', 'url': conf['url'], 'inLanguage': 'es-PE',
                   'description': descripcion})
    for clave, valor in {'cabeza': cabeza(conf, '', '', titulo, descripcion, anuncios=True) + ld, 'n': f'{len(promos):,}', 'leido': leido,
                         'tarjetas': tarjetas(promos, hoy, conf), 'guias': lista_guias(guias, ''), 'anuncio': anuncio(conf),
                         'pie': pie(conf, '')}.items():
        portada = portada.replace('<!--{{' + clave + '}}-->', valor)
    (destino / 'index.html').write_text(portada, 'utf-8')

    for archivo in ('favicon.svg', 'og.png', 'sitio.css'):
        shutil.copy(WEB / archivo, destino / archivo)
    shutil.copytree(WEB / 'img', destino / 'img')
    # las guías con tablas cambian con el catálogo; las páginas legales, solo cuando se editan
    direcciones = [('', lectura[:10])] + [(p['ruta'], lectura[:10] if '{{datos ' in p['cuerpo'] else p['fecha'])
                                                      for p in paginas if p['ruta'] != '404.html']
    (destino / 'sitemap.xml').write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
        ''.join(f'<url><loc>{escape(conf["url"] + r)}</loc><lastmod>{f}</lastmod></url>\n' for r, f in direcciones) + '</urlset>\n', 'utf-8')
    (destino / 'robots.txt').write_text(f'User-agent: *\nAllow: /\n\nSitemap: {conf["url"]}sitemap.xml\n', 'utf-8')
    if conf['adsense']:
        (destino / 'ads.txt').write_text(f'google.com, {conf["adsense"][3:]}, DIRECT, f08c47fec0942fa0\n', 'utf-8')
    if not conf['correo']:
        print('AVISO: falta «correo» en web/sitio.json; la página de contacto no se publica.')
    return {'paginas': len(paginas) + 1, 'afiliados': conf['afiliados']}
