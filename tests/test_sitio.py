"""Lo que rodea a la herramienta: páginas, anuncios, enlaces de afiliado y sitemap."""
import re
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import sitio  # noqa: E402

HOY = date(2026, 12, 22)  # martes
URL = 'https://ejemplo.pe/'


def fila(local, programa, tipo, valor, regular=0, detalle='algo', vence='', nota='', **extra):
    return [local, programa, tipo, valor, regular, '', vence, detalle, nota, programa, {'url': 'https://tienda.pe/x?a=1&b=2', **extra}]


FILAS = [
    fila('Bembos', 'Yape', 'precio', 10, 20, 'Combo <b>'),
    fila('Vencido', 'Yape', 'precio', 1, 100, vence='2026-12-21'),
    fila('Solo jueves', 'Yape', 'porcentaje', 90, dias=[4]),
    fila('Alfa', 'Tarjeta Caja Arequipa', 'porcentaje', 20, tope=60, min=200, ciudad='AQP'),
    fila('Tottus', 'Tarjeta CMR Falabella', 'porcentaje', 95, detalle='Sixpack de cerveza', dias=[2]),
    fila('SKY Airline', 'SKY Airline', 'precio', 40, detalle='Arequipa → Cusco · solo ida', nota='Sale el 6 mar 2027 · Basic', cat='Vuelos', ciudad='AQP', mon='USD'),
    fila('JetSMART', 'JetSMART', 'precio', 67, detalle='Arequipa → Cusco · solo ida', nota='Sale el 4 ago 2027 · x', cat='Vuelos', ciudad='AQP'),
]


class Sitio(unittest.TestCase):
    def armar(self, **conf):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        base = {'url': URL, 'correo': '', 'adsense': '', 'bloque_anuncio': '', 'afiliados': {}, **conf}
        datos = {'actualizado': '2026-12-22T18:00', 'filas': FILAS, 'tc': 3.5, 'estado': {'yape': {'leido': '2026-12-22T09:53'}}}
        with mock.patch.object(sitio, 'leer_json', return_value=base), mock.patch.object(sitio, 'hoy_lima', return_value=HOY), \
                mock.patch('builtins.print'):
            sitio.armar_sitio(datos, Path(carpeta.name))
        return {str(f.relative_to(carpeta.name)): f.read_text('utf-8') for f in Path(carpeta.name).rglob('*') if f.is_file() and f.suffix not in ('.png', '.webp')}

    def test_sin_configurar_no_hay_nada_de_google_ni_contacto(self):
        s = self.armar()
        self.assertNotIn('ads.txt', s)
        self.assertNotIn('contacto/index.html', s)
        for ruta, html in s.items():
            self.assertNotIn('adsbygoogle', html, ruta)
            self.assertNotIn('contacto/"', html, ruta)
            self.assertNotIn('{{', html, ruta)

    def test_todos_los_enlaces_internos_existen(self):
        s = self.armar(correo='hola@ejemplo.pe')
        for ruta, html in s.items():
            if not ruta.endswith('.html'):
                continue
            for destino in re.findall(r'href="((?!https?:|mailto:|#|\$)[^"]*)"', html):
                p = (Path('/') / Path(ruta).parent / destino.split('?')[0]).resolve().relative_to('/')
                self.assertTrue(str(p) in s or str(p / 'index.html') in s, f'{ruta} → {destino}')

    def test_anuncios_solo_donde_hay_contenido(self):
        s = self.armar(adsense='ca-pub-1234567890123456', bloque_anuncio='99')
        self.assertEqual(s['ads.txt'], 'google.com, pub-1234567890123456, DIRECT, f08c47fec0942fa0\n')
        for ruta in ('index.html', 'guias/promos-en-arequipa/index.html'):
            self.assertIn('data-ad-slot="99"', s[ruta])
            self.assertIn('<span>Publicidad</span>', s[ruta])
        for ruta in ('privacidad/index.html', 'aviso-legal/index.html', '404.html', 'guias/index.html'):
            self.assertNotIn('adsbygoogle', s[ruta])
        with self.assertRaises(SystemExit):
            self.armar(adsense='pub-123')

    def test_afiliados(self):
        url, rel = sitio.enlace('https://www.tienda.pe/x?a=1&b=2', {'tienda.pe': 'https://red.com/c?u={url}'})
        self.assertEqual((url, rel), ('https://red.com/c?u=https%3A%2F%2Fwww.tienda.pe%2Fx%3Fa%3D1%26b%3D2', 'sponsored noopener'))
        self.assertEqual(sitio.enlace('https://otratienda.pe/', {'tienda.pe': 'z{url}'}), ('https://otratienda.pe/', 'noopener'))
        self.assertIn('enlaces son de afiliado', self.armar(afiliados={'tienda.pe': 'https://red.com/c?u={url}'})['index.html'])

    def test_portada_escrita_en_el_html(self):
        portada = self.armar()['index.html']
        tarjetas = re.findall(r'<div class="pc-loc">([^<$]+)</div>', portada)
        self.assertEqual(tarjetas, ['Bembos', 'Alfa'])  # ni vencidas, ni de otro día, ni alcohol, ni vuelos
        self.assertIn('Combo &lt;b&gt;', portada)
        self.assertIn('22\u00a0dic\u00a02026, 09:53', portada)  # la hora de lectura, no la de armado

    def test_los_dibujos_existen(self):
        html = (sitio.WEB / 'index.html').read_text('utf-8')
        bloque = html[html.index('const DIBUJO_CAT='):html.index('const sinTildes=')]
        nombres = set(re.findall(r"/,'(\w+)'\]", bloque)) | set(re.findall(r"'!?([a-z_]+)'[,}]", bloque)) | {'dinero'}
        self.assertGreater(len(nombres), 100)
        self.assertEqual(nombres - {f.stem for f in (sitio.WEB / 'img').glob('*.webp')}, set())
        self.assertEqual(set(re.findall(r"^ '([^']+)':\['", bloque, re.M)),
                         {'Comida', 'Entretenimiento', 'Farmacia y salud', 'Ropa y zapatos', 'Viajes', 'Compras y servicios'})

    def test_tablas(self):
        s = self.armar()
        self.assertIn('<b>S/ 300</b> (mínimo S/ 200)', s['guias/tope-minimo-y-precio-antes/index.html'])
        vuelos = s['guias/vuelos-baratos-desde-arequipa-lima-y-cusco/index.html']
        self.assertIn('<b>S/ 67.00</b>', vuelos)
        self.assertIn('<b>US$ 40.00</b> <span class="con">≈\u00a0S/\u00a0140</span>', vuelos)
        self.assertIn('sitemap.xml', s['robots.txt'])
        self.assertIn(f'<loc>{URL}guias/promos-en-arequipa/</loc>', s['sitemap.xml'])


if __name__ == '__main__':
    unittest.main()
