"""Casos reales que alguna vez se leyeron mal. Correr: python -m unittest discover -s tests"""
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import comida  # noqa: E402
import comun  # noqa: E402
import fuentes  # noqa: E402
import refrescar  # noqa: E402
import reporte  # noqa: E402
import tiendas  # noqa: E402
import viajes  # noqa: E402

HOY = date(2026, 12, 22)


class Lectores(unittest.TestCase):
    def setUp(self):
        for modulo in (comun, fuentes, viajes, refrescar):
            parche = mock.patch.object(modulo, 'hoy_lima', return_value=HOY)
            parche.start()
            self.addCleanup(parche.stop)

    def leer(self, lector, paginas, *args):
        """Corre un lector con páginas de mentira: gana la primera cuya clave aparece en la dirección o en lo que se le manda."""
        def bajar(url, *_, datos=None, **__):
            return next(html for clave, html in paginas.items() if clave in f'{url} {json.dumps(datos)}')
        with mock.patch.multiple(fuentes, bajar=bajar), mock.patch.multiple(viajes, bajar=bajar), \
                mock.patch.multiple(comida, bajar=bajar), mock.patch.multiple(tiendas, bajar=bajar):
            return lector(*args)

    # ── textos ──
    def test_precios(self):
        for texto, esperado in (('S/ 1985', [1985]), ('S/ 1,699.', [1699]), ('S/ 1 200', [1200]), ('S/. 49.90', [49.9]),
                                ('S/ 50 120 minutos', [50]), ('S/12,345.60', [12345.6])):
            self.assertEqual(comun.precios(texto), esperado, texto)

    def test_ofertas(self):
        casos = {
            'Dos Pizzas Grandes (+S/6 Agrega 3 Palitos) S/29.90 S/55.80': ('precio', 29.9, 55.8, {}),
            '20% dsct adicional en vinos. Por compras desde S/ 199.90. Máximo S/ 60 de descuento.':
                ('porcentaje', 20, 0, {'min': 199.9, 'tope': 60}),
            'S/ 30 de dsct. adicional. Por compras desde S/ 150': ('monto', 30, 0, {'min': 150}),
            'Canasta desde S/59.90 + 10% adicional con TC': ('porcentaje', 10, 0, {'min': 59.9}),
            'Paga S/60 y Juega S/60 Extra': ('precio', 60, 120, {}),
            'En web desde S/130 30% DESCUENTO': ('porcentaje', 30, 0, {'min': 130}),
            'ENVÍO GRATIS POR COMPRAS MAYORES A S/300': ('variable', 0, 0, {'min': 300}),
            '2do pack de huevos 50% DESCUENTO': ('variable', 0, 0, {}),
            'Buffet Tea Time Navideño': None}
        for texto, esperado in casos.items():
            self.assertEqual(comun.leer_oferta(texto), esperado, texto)

    def test_vigencia(self):
        casos = {'Del 17 al 31 de diciembre de 2026': ('2026-12-17', '2026-12-31'),
                 'Del 01 de enero al 31 de diciembre 2026': ('2026-01-01', '2026-12-31'),
                 'desde el 01/10/2026 al 31/10/2026. Inicio de vigencia hasta 31/03/2027': ('2026-10-01', '2026-10-31'),
                 'será hasta abril de 2027': ('', '2027-04-30'),
                 'La fecha de vigencia es hasta fines de setiembre': ('', '2026-09-30'),
                 'a partir del 17 de Noviembre': ('2026-11-17', '')}
        for texto, esperado in casos.items():
            self.assertEqual(comun.vigencia(texto), esperado, texto)

    def test_dias(self):
        casos = {'Válido de lunes a viernes. No aplica feriados, sábados ni domingos': [1, 2, 3, 4, 5],
                 'Lunes a jueves de 12 a 10 / Viernes y sábados hasta las 11 / Domingos hasta las 9': [],
                 'Sábado 10% de dscto': [6], 'No aplica los domingos ni feriados': [1, 2, 3, 4, 5, 6], 'Todos los días': []}
        for texto, esperado in casos.items():
            self.assertEqual(comun.dias_validos(texto), esperado, texto)

    def test_categorias(self):
        casos = {('Kunturfly: Vuelo en Parapente + Video', 'entretenimiento'): 'Parques y juegos',
                 ('Lavado, desinfección y perfumado de alfombra', ''): 'Hogar y regalos', ('Miércoles Gourmet', ''): 'Varios',
                 ('Full day Paracas: tour y traslados', 'viajes'): 'Tours de un día', ('Hertz: 15% en alquiler de vehículos', ''): 'Transporte'}
        for (texto, pista), esperado in casos.items():
            self.assertEqual(comun.categoria(texto, pista), esperado, texto)

    # ── fuentes ──
    def test_interbank_solo_la_pestana_vigente(self):
        promo = '<div><p><strong>{}</strong></p><ul><li>¡Exclusivo con Plin de Interbank! Del 01 al {}: {}</li></ul></div>'
        html = ('<div id="tab-todas-nuestras-promos" class="a-html-content is-active">'
                + promo.format('KFC', '31 de diciembre del 2026', '4 Piezas de Pollo a S/29.90 (precio regular S/41.60).')
                + promo.format('Oxxo', '31 de diciembre del 2026', '2 Aguas a S/3.00 (precio regular S/4.40).')
                + '</div><div id="tab-restaurantes" class="a-html-content">'
                + promo.format('KFC', '30 de junio del 2026', '4 Piezas a S/19.90 (precio regular S/41.60).')
                + '</div><div class="obs"><p>Creditex</p><ul><li>10% dcto. Consumo máximo S/100.</li></ul></div>')
        filas = self.leer(fuentes.leer_interbank, {'': html})
        self.assertEqual([(f[0], f[3], f[4], f[5], f[6]) for f in filas],
                         [('KFC', 29.9, 41.6, '2026-12-01', '2026-12-31'), ('OXXO', 3, 4.4, '2026-12-01', '2026-12-31')])

    def test_papajohns_no_confunde_el_agregado(self):
        html = ('<li class="product-item"><a class="product-item-link" href="https://pj/duo">Dúo</a>'
                '<div class="product-item-description">Dos Pizzas (+S/6 Agrega 3 Palitos)</div>'
                '<span data-price-type="finalPrice" data-price-amount="29.9"></span>'
                '<span data-price-type="oldPrice" data-price-amount="55.8"></span></li>')
        f, = self.leer(comida.leer_marca, {'': html}, 'Papa Johns', 'https://www.papajohns.com.pe')
        self.assertEqual((f[3], f[4], f[10]['url']), (29.9, 55.8, 'https://pj/duo'))

    def test_marcas_con_codigo_de_yape_u_otro(self):
        def producto(nombre, que, final, antes=''):
            return (f'<li class="product-item"><a class="product-item-link" href="https://b/{norm_url(nombre)}">{nombre}</a>'
                    f'<div class="product-item-description">{que}</div><span data-price-type="finalPrice" data-price-amount="{final}"></span>'
                    + (f'<span data-price-type="oldPrice" data-price-amount="{antes}"></span>' if antes else '') + '</li>')

        def norm_url(x):
            return comun.norm(x).replace(' ', '-')
        html = (producto('Yape Dúo', 'Con el código yape, por S/20.90 llévate 1 clásica regular y 2 papas regulares', 43.6)
                + producto('Pausa Yape', 'Con el código yape, por S/17.90 llévate 8 alitas. Válido solo los lunes en la web.', 44.75)
                + producto('Combo A la Tinka', 'Con el código de LA TINKA, por S/19.90 lleva 1 Chaufa', 28.7)
                + producto('Entel 2x1 Royal', '2 Royal medianas, 2 papas medianas a S/26.80', 55.6)
                + producto('Martes y Jueves', '1 Queso Tocino y Nuggets x4', 25.9, 53.6))
        filas = self.leer(comida.leer_marca, {'': html}, 'Bembos', 'https://www.bembos.com.pe')
        self.assertEqual([(f[1], f[3], f[4], f[10].get('dias', [])) for f in filas],
                         [('Yape', 20.9, 43.6, []), ('Yape', 17.9, 44.75, [1]), ('Código promocional', 19.9, 28.7, []),
                          ('Código promocional', 26.8, 55.6, []), ('Web/app de la marca', 25.9, 53.6, [2, 4])])
        self.assertEqual((filas[0][7], filas[0][10]['como']),
                         ('Yape Dúo: 1 clásica regular y 2 papas regulares', 'Pide en bembos.com.pe, ingresa el código YAPE y paga con Yape'))

    def test_yape_con_su_ficha(self):
        lista = ('# Promos vigentes\n\n'
                 '- KFC: 1 Krunchy BBQ a S/ 9.90 en KFC con Yape · S/ 9.90 (antes S/ 13.90) · Yape · hasta el 27 de diciembre · https://d/kfc\n'
                 '- Tambo: 2 Tortas A 7.90 Dic26 a S/ 7.90 en Tambo con Yape · S/ 7.90 (antes S/ 10.80) · Yape · hasta el 6 de enero · https://d/tambo\n'
                 "- Papa John's: 1 Pizza a S/ 11.90 en Papa John's con Plin · S/ 11.90 · Plin · hasta el 31 de diciembre · https://d/plin\n"
                 '- El Tambo II: No aplica feriados: 1/4 Pollo a S/ 18.50 en El Tambo II con Yape · S/ 18.50 (antes S/ 28.90) · Yape · hasta el 27 de diciembre · https://d/dos\n'
                 '# Ofertas online activas\n- Ripley: algo · S/ 1.00 · Yape · hasta el 1 de enero · https://d/no\n')

        def ficha(pasos, *condiciones):
            return ('<main><h2>Cómo conseguirla</h2><p>1</p><p>' + pasos + '</p><h2>Condiciones</h2>' + ''.join(f'<li>{c}</li>' for c in condiciones)
                    + '<p>Esta promo no se compra en El Datero.</p></main>')
        paginas = {'llms-full': lista,
                   'd/kfc': ficha('Pide en caja.', 'Es una promo exclusiva para pagar con Yape.', 'Máximo 2 promociones por usuario al día.',
                                  'Válida solo en provincia.'),
                   'd/tambo': ficha('Pide en caja.', 'Presenta el código YAP1MDIC26 en un establecimiento físico participante de Tambo.'),
                   'd/dos': ficha('Compra el cupón dentro de Yape.', 'Solo de Lunes a Viernes.', 'Válida en locales a nivel nacional, excepto en Puno.')}
        with tempfile.TemporaryDirectory() as carpeta, mock.patch.object(comun, 'locales_conocidos', return_value={'KFC': '', 'Tambo': ''}), \
                mock.patch.object(comun, 'DATA', Path(carpeta)):
            kfc, tambo, dos = self.leer(comida.leer_yape, paginas)
        self.assertEqual((kfc[0], kfc[1], kfc[3], kfc[4], kfc[6], kfc[7]), ('KFC', 'Yape', 9.9, 13.9, '2026-12-27', '1 Krunchy BBQ'))
        self.assertEqual((kfc[10]['max'], kfc[10]['ciudad'], kfc[10]['conf']), (2, 'AQP,Cusco,Otras', 'rep'))
        self.assertEqual((tambo[6], tambo[7], tambo[10]['como']), ('2027-01-06', '2 Tortas', 'En caja, di el código YAP1MDIC26 y paga con Yape'))
        self.assertEqual((dos[0], dos[7], dos[10]['dias'], dos[10].get('ciudad', '')), ('El Tambo II', '1/4 Pollo', [1, 2, 3, 4, 5], ''))  # no es la tienda Tambo
        self.assertIn('app Yape', dos[10]['como'])

    # ── tiendas ──
    def test_falabella_separa_el_precio_con_cmr(self):
        def producto(nombre, marca, vende='Falabella', **precios):
            return {'displayName': nombre, 'brand': marca, 'url': f'https://f/{comun.norm(nombre)}', 'sellerName': vende,
                    'prices': [{'type': t, 'price': [v]} for t, v in precios.items()]}
        creatinas = [producto('Creatina Monohidratada - 1Kg', 'Applied Nutrition', 'Colosal Shop', cmrPrice='129.90', eventPrice='139', normalPrice='200'),
                     producto('Creatina UN 500g - Vainilla', 'Universe', eventPrice='92', normalPrice='220'),
                     producto('Creatina UN 500g Chocolate', 'Universe', eventPrice='92', normalPrice='220'),  # la misma en otro sabor
                     producto('Creatina casi sin rebaja', 'Otra', eventPrice='95', normalPrice='100'),
                     producto('Shaker para creatina', 'Otra', eventPrice='10', normalPrice='50')]
        datos = {'props': {'pageProps': {'results': creatinas}}}
        vacia = '<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"results":[]}}}</script>'
        filas = self.leer(tiendas.leer_falabella_tienda, {
            'Ntt=creatina': f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(datos)}</script>', '': vacia})
        self.assertEqual([(f[1], f[3], f[4], f[7]) for f in filas],
                         [('Promo del local', 92, 220, 'Universe · Creatina UN 500g - Vainilla'),
                          ('Promo del local', 139, 200, 'Applied Nutrition · Creatina Monohidratada - 1Kg'),
                          ('Tarjeta CMR Falabella', 129.9, 200, 'Applied Nutrition · Creatina Monohidratada - 1Kg')])
        self.assertTrue(filas[2][8].startswith('Con otro medio de pago: S/139 · Lo vende Colosal Shop'), filas[2][8])

    def test_farmacia_precio_en_linea_y_con_sip(self):
        def producto(i, nombre, normal, en_linea, sip, stock=5):
            return {'id': i, 'name': nombre, 'slug': f's-{i}', 'brand': 'ISDIN', 'stock': stock, 'prescription': 'Venta Libre',
                    'presentations': [{'description': 'FRASCO 50 ML', 'price': normal, 'regularPrice': en_linea, 'offerPrice': sip}]}
        filas_web = [producto('1', 'Pack Isdin Fusion Fluid', 229.8, 144.9, 137.6), producto('2', 'Serum Isdinceutics', 200, 150, 0),
                     producto('3', 'Isdin Agotado SPF 50', 100, 50, 0, stock=0), producto('4', 'Isdin sin rebaja SPF 50', 100, 0, 0)]

        def pagina(rows):
            return f'<script id="ng-state">{json.dumps({"search-landing-ssr:/buscador": {"response": {"rows": rows}}})}</script>'
        filas = self.leer(tiendas.leer_farmacia, {'keyword=isdin': pagina(filas_web), '': pagina([])}, 'Inkafarma', 'https://inkafarma.pe')
        self.assertEqual([(f[1], f[3], f[4], f[10]['cat']) for f in filas],
                         [('Promo del local', 144.9, 229.8, 'Protector solar'), ('Billetera Sip', 137.6, 229.8, 'Protector solar'),
                          ('Promo del local', 150, 200, 'Piel y belleza')])
        self.assertEqual(filas[0][10]['url'], 'https://inkafarma.pe/producto/s-1/1')

    def test_calzado_con_tallas(self):
        def zapato(titulo, tipo, precio, antes, *tallas):
            return {'title': titulo, 'product_type': tipo, 'handle': comun.norm(titulo).replace(' ', '-'),
                    'variants': [{'title': t, 'price': precio, 'compare_at_price': antes, 'available': True} for t in tallas]}
        lote = [zapato('Botin One Mujer', 'Botines', '195.60', '489.00', '35', '36', '37'), zapato('Casaca Lina', 'Casacas', '50.00', '279.00', '4', '6', '8'),
                zapato('Zapato Solo Una Talla', 'Zapatos', '50.00', '300.00', '45')]
        f, = self.leer(tiendas.leer_hushpuppies, {'': json.dumps({'products': lote})})
        self.assertEqual((f[7], f[3], f[4]), ('Botin One Mujer · tallas 35 a 37', 195.6, 489))
        self.assertEqual(tiendas._con_tallas({}, ['28', '29', '31', '7,5'])['tallas'], 'tallas 7.5, 28, 29, 31')

    def test_cuponidad_lee_las_categorias_sin_mezclar_cupones(self):
        def cupon(i, comercio, titulo, lugar, precio):
            return (f'<div class="container__thumbnail"><a href="/{i}"><h3 class="thumbnail__provider">{comercio}</h3>'
                    f'<h2 class="thumbnail__title">{titulo}</h2><h3 class="thumbnail__place">{lugar}</h3>'
                    f'<div class="cd2-offer__amount">S/ {precio}</div></a></div>')
        tour = cupon('e', 'condor', 'Full Day Paracas', 'paracas', '129.00')
        paginas = {'viajes-3': cupon('d', 'tambo ii hotel campestre', 'Cieneguilla: Habitación Matrimonial', 'cieneguilla', '169.00') + tour,
                   'entretenimiento-7': '<section>' + cupon('a', 'cineplanet', 'Cineplanet: 2 Entradas', 'breña', '47.90')
                   + cupon('b', 'cinemark', 'Cinemark: Entrada 2D', 'varias sedes', '10.90')
                   + cupon('c', 'infinity park', 'Infinity Park Arequipa', 'arequipa', '27.00') + '</section>',
                   'servicios-1': tour, '-': '',  # el mismo cupón en dos categorías cuenta una vez, con el rubro de la primera
                   'cuponidad.pe/': '<div class="container__featured_home"><a href="/a"><p class="featured_home__price_original">S/ 80</p></a></div>'}
        filas = self.leer(fuentes.leer_cuponidad, paginas)
        self.assertEqual([(f[0], f[3], f[4], f[10].get('ciudad', ''), f[10].get('dest', '')) for f in filas],
                         [('Tambo II Hotel Campestre', 169, 0, '', 'Lima'), ('Condor', 129, 0, '', 'Ica'), ('Cineplanet', 47.9, 80, 'Lima', ''),
                          ('Cinemark', 10.9, 0, '', ''), ('Infinity Park', 27, 0, 'AQP', '')])
        self.assertEqual([f[10].get('cat') for f in filas[:2]], ['Hospedaje', 'Tours de un día'])

    def test_cuponatic_junta_categorias_y_portada(self):
        def cupon(i, empresa, titulo, precio, antes, termina, lugares=(), estado='disponible', desde=False):
            return {'id_descuento': i, 'nombre_empresa': empresa, 'titulo': titulo, 'valor_oferta_plano': precio, 'valor_original': antes,
                    'fecha_termino': f'{termina} 23:59:00', 'estado_venta': estado, 'mostrar_label_desde': desde, 'url_desktop': f'https://c/{i}',
                    'direcciones': [f'-12.1,-77.0,{x}' for x in lugares]}
        tour = cupon('1', 'Cuponatic', 'Full Day Montaña 7 Colores + Desayuno', '109.90', None, '2031-12-31')
        paginas = {'viajes-y-turismo': json.dumps([tour, cupon('2', 'Aventuras', '¡Vive Dubái en 6 días! Hotel 4★', '4522.00', 'S/ 4,760.00', '2027-05-04'),
                                                   cupon('3', 'X', 'Tour a Paracas', '50.00', None, '2031-12-31', estado='agotado')]),
                   'gastronomia': json.dumps([cupon('4', 'RODIZIO', 'Buffet de Carnes', '89.90', 'S/ 94.90', '2027-03-31', ['Los Olivos'], desde=True)]),
                   'entretenimiento': json.dumps([tour]),  # el mismo cupón en dos categorías cuenta una vez
                   'www.cuponatic': ''.join(f'<article class="prod_track" data-id="{i}" data-brand="{m}" data-nombre="{t}" data-price="69.00">'
                                            f'<a href="https://c/{i}"></a><span class="antes">S/ 130.00</span></article>'
                                            for i, m, t in (('4', 'Rodizio', 'Buffet'), ('5', 'ABC', 'Revisión Técnica para Auto')))}
        siete, dubai, buffet, auto = self.leer(fuentes.leer_cuponatic, paginas)
        self.assertEqual((siete[0], siete[3], siete[4], siete[6], siete[10]['dest'], siete[10]['cat']),
                         ('Cusco', 109.9, 0, '', 'Cusco', 'Tours de un día'))  # 2031 es «sin fecha de cierre»
        self.assertEqual((dubai[3], dubai[4], dubai[6], dubai[10]['dest']), (4522, 4760, '2027-05-04', 'Extranjero'))
        self.assertEqual((buffet[0], buffet[3], buffet[4], buffet[6], buffet[10]['ciudad']), ('Rodizio', 89.9, 94.9, '2027-03-31', 'Lima'))
        self.assertIn('según la opción', buffet[8])
        self.assertEqual((auto[0], auto[3], auto[4], auto[10]['cat']), ('ABC', 69, 130, 'Auto'))

    def test_cencosud_marca_vigencia_y_ciudad(self):
        lista = ('<div class="promo-item"><a class="link" data-item="7" href="https://cenco/vinos"></a>'
                 '<img alt="CAJA-WEB-METRO-wong-licores.jpg"><div class="desc"><label>Wong</label>'
                 '<h4>20% dsct adicional en vinos</h4><div class="disc">Por compras desde S/ 199.90. Máximo S/ 60 de descuento.</div>'
                 '</div></div>')
        api = json.dumps([{'id': 7, 'title': {'rendered': 'Wong Vinos'}, 'class_list': ['promotion_cat-wong', 'place-arequipa', 'place-lima'],
                           'content': {'rendered': '<h4>Vigencia</h4><p>Todos los sábados del 01 al 31 de diciembre de 2026</p><p>Condiciones</p>'}}])
        f, = self.leer(fuentes.leer_cencosud, {'wp-json': api, 'promociones': lista})
        self.assertEqual((f[0], f[2], f[3], f[5], f[6]), ('Wong', 'porcentaje', 20, '2026-12-01', '2026-12-31'))
        self.assertEqual((f[10]['ciudad'], f[10]['tope'], f[10]['dias']), ('AQP,Lima', 60, [6]))

    def test_falabella_lee_los_datos_de_la_pagina(self):
        dato = {'benefitCardsData': [{'benefitTitle': 'Bembos ', 'region': ['Arequipa'], 'quickFilters': [],
                'creditCards': ['CMR Visa Clásica', 'Tarjeta Débito Banco Falabella'],
                'benefitCard': {'title': 'Cheese, papa y gaseosa', 'description': 'Precio Regular S/19.90', 'topDiscountText': 'Combo a',
                                'centerDiscountText': 'S/12.90', 'bottomDiscountText': 'SÚPERPRECIO', 'discountDays': ['Miércoles'],
                                'linkUrl': '/promociones/detalle/bembos', 'initDate': '2026-08-21T10:00:00.000Z',
                                'endDate': '2027-01-01T04:59:00.000Z'}}]}
        html = f'<script>self.__next_f.push([1,{json.dumps(json.dumps(dato, ensure_ascii=False))}])</script>'
        f, = self.leer(fuentes.leer_falabella, {'': html})
        self.assertEqual(f[:7], ['Bembos', 'Tarjeta CMR Falabella', 'precio', 12.9, 19.9, '2026-08-21', '2026-12-31'])
        self.assertEqual((f[7], f[10]['ciudad'], f[10]['dias']), ('Cheese, papa y gaseosa · Precio Regular S/19.90', 'AQP', [3]))

    def test_telegram_separa_la_oferta_de_los_adornos(self):
        html = ('<div class="tgme_widget_message" data-post="concuponperu/1"><time datetime="2026-12-21T15:00:00+00:00"></time>'
                '<div class="tgme_widget_message_text">O F E R T A ❗️ #mercadolibre ✔️ Audífonos Bluetooth a sólo S/ 19.90 '
                '‼️ Stock depende de cada tienda. 🌐 AQUÍ ESTÁ EL LINK ! 🔥 Visto en @concuponperu ⚠️ Válido hasta agotar stock</div></div>')
        o, = self.leer(fuentes.leer_telegram, {'': html})
        self.assertEqual((o['t'], o['o'], o['p']), ('Mercado Libre', 'Audífonos Bluetooth a sólo S/ 19.90', 19.9))
        self.assertEqual(o['n'], 'Stock depende de cada tienda · Válido hasta agotar stock')

    # ── viajes ──
    def test_vuelos_una_fila_por_ruta_con_el_mas_barato(self):
        def tarifa(origen, destino, ida, precio, mon='PEN'):
            return {'originCity': origen, 'destinationCity': destino, 'departureDate': ida, 'returnDate': '', 'currencyCode': mon,
                    'formattedTotalPrice': precio, 'totalPrice': 66.03, 'usdTotalPrice': 19.04}
        tarifas = [tarifa('Arequipa', 'Cusco', '2027-01-27', 'S/67'), tarifa('Arequipa', 'Cusco', '2027-02-26', 'S/67'),
                   tarifa('Arequipa', 'Cusco', '2027-01-05', 'S/120'), tarifa('Arequipa', 'Cusco', '2026-12-22', 'S/10'),
                   tarifa('Lima', 'Santiago', '2027-03-01', 'S/1,119')]
        datos = {'props': {'pageProps': {'apolloState': {'data': {'StandardFareModule:1': {'fares': tarifas}}}}}}
        html = f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(datos)}</script>'
        cusco, santiago = self.leer(viajes.leer_aerolinea, {'': html}, 'JetSMART')
        self.assertEqual((cusco[3], cusco[6], cusco[7]), (67, '2027-02-26', 'Arequipa → Cusco · solo ida'))
        self.assertTrue(cusco[8].startswith('Sale el 27 ene, 26 feb 2027'), cusco[8])
        self.assertEqual((cusco[10]['ciudad'], cusco[10]['dest'], cusco[10]['tc']), ('AQP', 'Cusco', 3.468))
        self.assertEqual((santiago[3], santiago[10]['dest']), (1119, 'Extranjero'))

    def test_diners_manda_la_fecha_de_la_ficha(self):
        lista = '<a href="https://d/modotravel/star-peru">40% Star Perú</a><a href="https://d/modotravel/ciudad/ica">Ica</a>'
        hotel = ('<div class="bannerDetail__content"><h5>Hotel Viñas</h5><div class="bannerDetail__content--item">25% de descuento</div></div>'
                 '<div class="termsDetail__wrapper">Condiciones Válido hasta el 28 de diciembre de 2026.</div>')
        ficha = ('<div class="bannerDetail__content"><h5>Star Perú</h5><div class="bannerDetail__content--item">40% de descuento con el cupón '
                 '"D40"</div></div><div class="termsDetail__wrapper"><h4>Condiciones</h4>Compras del 01 de mayo al 31 de julio de 2026.</div>')
        filas = self.leer(viajes.leer_diners, {'star-peru': ficha, 'hotel-vinas': hotel, 'modotravel/ciudad/ica':
                                               '<a href="https://d/modotravel/hotel-vinas">Viñas</a>', 'modotravel': lista})
        self.assertEqual((filas[0][3], filas[0][6], filas[0][10]['como']), (40, '2026-07-31', 'Usa el código D40'))
        self.assertEqual((filas[1][0], filas[1][3], filas[1][10]['dest']), ('Hotel Viñas', 25, 'Ica'))  # solo salía en el filtro de Ica
        self.assertEqual(refrescar.limpiar(filas), (filas[1:], {'vencida': 1}))

    def test_paquetes_hasta_cuando_valen(self):
        casos = {'Válido todo el año 2026 y 2027.Tarifa no aplica en temporada alta (Semana Santa, Fiestas Patrias)': '2027-12-31',
                 'Mínimo 02 personas. Tarifas válidas hasta el 30/06/2026\nNo aplica para feriados': '2026-06-30',
                 'Vigentes de enero a diciembre del año 2025, en temporada regular.': '2025-12-31',
                 'Valido todo el 2026 hasta marzo del 2027, incluye IGV': '2027-03-31',
                 'La promoción no aplica para feriados de semana santa, navidad y 28 de julio.': '',
                 'Tarifa no válida para la Fiesta del Raymillacta del 01 al 10 de junio': '',
                 'No válido en feriados, válido hasta el 26 de Diciembre del 2026': '2026-12-26',
                 'Oferta vigente durante todo el año': ''}
        for texto, esperado in casos.items():
            self.assertEqual(viajes._vence_ytqp(texto), esperado, texto)

    def test_paquetes_junta_las_tres_pestanas_con_su_ficha(self):
        def tarjeta(i, destino, titulo, dura, precio, campana='Oferta regular'):
            return (f'<div class="divCard"><span class="spanOferta">{campana}</span><p class="pDestino">{destino}</p><h3>{titulo}</h3>'
                    f'<p class="pDuracion">{dura}</p><p class="pPrecio">S/ {precio}</p><p class="pAntes">Antes S/ 1400</p>'
                    f'<a onclick="mostrarDetalleOferta({i}); return false;">Ver</a></div>')

        def ficha(i, terminos):
            return json.dumps({'Url': f'oferta-{i}', 'Html': '<p class="pAgencia"><strong>Empresa:</strong> <span>QUECHUA TOURS</span></p>'
                               '<div class="divAcordeon"><a class="btnAcordeon">Términos y Condiciones</a><div class="divAcordeonBody">'
                               f'<ul><li>{"</li><li>".join(terminos)}</li></ul></div></div>'})
        paginas = {'"TipoOferta": 1': json.dumps({'Html': tarjeta(1, 'Cusco', 'MACHU PICCHU EN TREN', '03 Días / 02 Noches', 1199)
                                                  + tarjeta(2, 'Ayacucho', 'Pascua', '02 Días / 01 Noche', 500, 'Semana Santa')}),
                   '"TipoOferta": 2': json.dumps({'Html': tarjeta(3, 'Callao', 'Hotel Tartar', '01 Noche', 200)}),
                   '"TipoOferta": 3': json.dumps({'Html': tarjeta(4, 'Puno', 'Islas Uros', 'Full Day (Día completo)', 25)}),
                   '"Id": 1': ficha(1, ['Precio por persona', 'Mínimo de personas para aplicar la oferta: 2', 'Válido hasta el 31/12/26']),
                   '"Id": 2': ficha(2, ['Sujeto a disponibilidad']), '"Id": 3': ficha(3, ['No aplica para feriados nacionales']),
                   '"Id": 4': ficha(4, ['No hay mínimo de personas. Válido hasta el 31 de julio del 2026'])}
        with tempfile.TemporaryDirectory() as carpeta, mock.patch.object(comun, 'DATA', Path(carpeta)):
            filas = self.leer(viajes.leer_ytqp, paginas)
        machu, hotel, uros = filas  # Semana Santa ya pasó y no dice hasta cuándo vale: no entra
        self.assertEqual(machu[:9], ['Cusco', 'Promo del local', 'precio', 1199, 1400, '', '2026-12-31',
                                     'Machu Picchu en Tren · 3 días / 2 noches', 'La ofrece Quechua Tours · mínimo 2 personas · precio por persona'])
        self.assertEqual((machu[10]['url'], machu[10]['cat']), ('https://www.ytuqueplanes.com/ofertas/oferta-1', 'Paquetes y tours'))
        self.assertEqual((hotel[7], hotel[10]['dest'], hotel[10]['cat']), ('Hotel Tartar · 1 noche', 'Lima', 'Hospedaje'))
        self.assertIn('no vale en feriados', hotel[8])
        self.assertEqual((uros[7], uros[10]['cat']), ('Islas Uros · día completo', 'Tours de un día'))
        self.assertNotIn('mínimo', uros[8])
        self.assertEqual(refrescar.limpiar(filas)[1], {'vencida': 1})

    # ── reporte ──
    def test_reporte_resume_las_tiendas(self):
        filas = [comun.fila('Oechsle', 'Promo del local', 'Tienda online', 'Creatina A', 'precio', 50, 100, cat='Proteínas y creatina', prod=1),
                 comun.fila('Inkafarma', 'Billetera Sip', 'Billetera Sip', 'Creatina B', 'precio', 30, 100, cat='Proteínas y creatina', prod=1),
                 comun.fila('Footloose', 'Promo del local', 'Tienda online', 'Zapato', 'precio', 40, 160, cat='Calzado', prod=1),
                 comun.fila('KFC', 'Yape', 'Yape', '1 Krunchy', 'precio', 1, 100)]
        self.assertEqual(reporte.rebajas_de_tienda(filas), [
            '### 🛒 Lo más rebajado en farmacia y zapatos', '- Calzado: Zapato a **S/ 40.00** (antes S/ 160.00) en Footloose',
            '- Proteínas y creatina: Creatina B a **S/ 30.00** (antes S/ 100.00) en Inkafarma con Billetera Sip', ''])
        self.assertEqual(reporte.rebajas_de_tienda(filas[3:]), [])

    # ── controles ──
    def test_fichas_se_abren_solo_cuando_toca(self):
        guardadas = {'nueva': None, 'vigente': ('2026-12-10', '2026-12-31'), 'vencida ayer': ('2026-12-10', '2026-12-21'),
                     'vencida y recién leída': ('2026-12-21', '2026-12-20'), 'de hace un mes': ('2026-11-22', ''), 'no abre': ('2026-11-01', ''),
                     'ya no está en la web': ('2026-12-10', '')}
        abiertas = []

        def abrir(clave):
            abiertas.append(clave)
            if clave == 'no abre':
                raise RuntimeError('caída')
            return {'vence': '2027-01-31'}
        with tempfile.TemporaryDirectory() as carpeta, mock.patch.object(comun, 'DATA', Path(carpeta)), mock.patch('builtins.print'):
            comun.guardar_json(Path(carpeta) / 'f.json', {k: {'leida': v[0], 'vence': v[1]} for k, v in guardadas.items() if v})
            fichas = comun.fichas_guardadas('f.json', list(guardadas)[:-1], abrir, lambda f: f['vence'])
            self.assertEqual(comun.leer_json(Path(carpeta) / 'f.json'), fichas)
        self.assertEqual(abiertas, ['nueva', 'vencida ayer', 'de hace un mes', 'no abre'])
        self.assertEqual((fichas['vencida ayer']['vence'], fichas['no abre']['leida']), ('2027-01-31', '2026-11-01'))
        self.assertNotIn('ya no está en la web', fichas)

    def test_limpiar_deja_fuera_lo_que_no_puede_ser(self):
        buena = comun.fila('Bembos', 'Yape', 'Yape', 'Combo royal', 'precio', 12.9, 27.7)
        filas = [buena, list(buena), comun.fila('Papa Johns', 'x', 'x', 'Dúo de pizzas', 'precio', 6, 55.8),
                 comun.fila('logo-negro-espacio-200', 'x', 'x', 'Alquiler', 'porcentaje', 20)]
        self.assertEqual(refrescar.limpiar(filas),
                         ([buena], {'repetida': 1, 'precio imposible': 1, 'sin nombre o detalle claro': 1}))
        otra = comun.fila('KFC', 'Yape', 'Yape', 'Dúo de alitas', 'precio', 9.9)
        self.assertEqual(refrescar.limpiar([otra, buena]), ([buena, otra], {}))  # siempre en el mismo orden


if __name__ == '__main__':
    unittest.main()
