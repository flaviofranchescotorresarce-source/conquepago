"""Casos reales que alguna vez se leyeron mal. Correr: python -m unittest discover -s tests"""
import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import comun  # noqa: E402
import fuentes  # noqa: E402
import refrescar  # noqa: E402
import viajes  # noqa: E402

HOY = date(2026, 12, 22)


class Lectores(unittest.TestCase):
    def setUp(self):
        for modulo in (comun, fuentes, viajes, refrescar):
            parche = mock.patch.object(modulo, 'hoy_lima', return_value=HOY)
            parche.start()
            self.addCleanup(parche.stop)

    def leer(self, lector, paginas, *args):
        """Corre un lector con páginas de mentira: gana la primera cuya clave aparece en la dirección."""
        def bajar(url, *_, **__):
            return next(html for clave, html in paginas.items() if clave in url)
        with mock.patch.object(fuentes, 'bajar', bajar), mock.patch.object(viajes, 'bajar', bajar):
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
                 'a partir del 17 de Noviembre': ('2026-11-17', '')}
        for texto, esperado in casos.items():
            self.assertEqual(comun.vigencia(texto), esperado, texto)

    def test_dias(self):
        casos = {'Válido de lunes a viernes. No aplica feriados, sábados ni domingos': [1, 2, 3, 4, 5],
                 'Lunes a jueves de 12 a 10 / Viernes y sábados hasta las 11 / Domingos hasta las 9': [],
                 'Sábado 10% de dscto': [6]}
        for texto, esperado in casos.items():
            self.assertEqual(comun.dias_validos(texto), esperado, texto)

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
        f, = self.leer(fuentes.leer_papajohns, {'': html})
        self.assertEqual((f[3], f[4], f[10]['url']), (29.9, 55.8, 'https://pj/duo'))

    def test_cuponidad_no_mezcla_cupones(self):
        def cupon(i, comercio, titulo, lugar, precio):
            return (f'<div class="container__thumbnail"><a href="/{i}"><h3 class="thumbnail__provider">{comercio}</h3>'
                    f'<h2 class="thumbnail__title">{titulo}</h2><h3 class="thumbnail__place">{lugar}</h3>'
                    f'<div class="cd2-offer__amount">S/ {precio}</div></a></div>')
        portada = ('<section>' + cupon('a', 'cineplanet', 'Cineplanet: 2 Entradas', 'breña', '47.90')
                   + cupon('b', 'cinemark', 'Cinemark: Entrada 2D', 'varias sedes', '10.90')
                   + cupon('c', 'infinity park', 'Infinity Park Arequipa', 'arequipa', '27.00') + '</section>')
        viaje = cupon('d', 'tambo ii hotel campestre', 'Cieneguilla: Habitación Matrimonial', 'cieneguilla', '169.00')
        filas = self.leer(fuentes.leer_cuponidad, {'viajes-3': viaje, 'cuponidad.pe/': portada})
        self.assertEqual([(f[0], f[3], f[10].get('ciudad', ''), f[10].get('dest', '')) for f in filas],
                         [('Cineplanet', 47.9, 'Lima', ''), ('Cinemark', 10.9, '', ''), ('Infinity Park', 27, 'AQP', ''),
                          ('Tambo II Hotel Campestre', 169, '', 'Lima')])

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
        lista = '<a href="https://d/modotravel/star-peru">40% Star Perú</a>'
        ficha = ('<div class="bannerDetail__content"><h5>Star Perú</h5><div class="bannerDetail__content--item">40% de descuento con el cupón '
                 '"D40"</div></div><div class="termsDetail__wrapper"><h4>Condiciones</h4>Compras del 01 de mayo al 31 de julio de 2026.</div>')
        filas = self.leer(viajes.leer_diners, {'star-peru': ficha, 'modotravel': lista})
        self.assertEqual((filas[0][3], filas[0][6], filas[0][10]['como']), (40, '2026-07-31', 'Usa el código D40'))
        self.assertEqual(refrescar.limpiar(filas), ([], {'vencida': 1}))

    # ── controles ──
    def test_limpiar_deja_fuera_lo_que_no_puede_ser(self):
        buena = comun.fila('Bembos', 'Yape', 'Yape', 'Combo royal', 'precio', 12.9, 27.7)
        filas = [buena, list(buena), comun.fila('Papa Johns', 'x', 'x', 'Dúo de pizzas', 'precio', 6, 55.8),
                 comun.fila('logo-negro-espacio-200', 'x', 'x', 'Alquiler', 'porcentaje', 20)]
        self.assertEqual(refrescar.limpiar(filas),
                         ([buena], {'repetida': 1, 'precio imposible': 1, 'sin nombre o detalle claro': 1}))


if __name__ == '__main__':
    unittest.main()
