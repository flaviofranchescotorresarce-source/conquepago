"""Une data/base.json con lo último bueno de cada fuente y arma _site/ para GitHub Pages.

Freno de seguridad: si el catálogo queda con menos de MINIMO filas, termina con error y no se publica nada.
"""
import shutil
import sys
from statistics import median

from comun import DATA, RAIZ, ahora_lima_iso, guardar_json, leer_json
from fuentes import FUENTES
from sitio import armar_sitio

MINIMO = 210
SITIO = RAIZ / '_site'


def armar():
    base = leer_json(DATA / 'base.json')['filas']
    guardado = leer_json(DATA / 'estado.json', {})
    estado = {f['id']: guardado[f['id']] for f in FUENTES if f['id'] in guardado}
    leidas = {f['id']: leer_json(DATA / 'fuentes' / f'{f["id"]}.json') for f in FUENTES}
    activas = [f for f in FUENTES if leidas[f['id']] and not f.get('relampago')]

    filas = [r for r in base if not any(f['propias'](r) for f in activas)]
    for f in activas:
        filas += leidas[f['id']]['filas']

    relampago = []
    for f in FUENTES:
        if f.get('relampago') and leidas[f['id']]:
            relampago = leidas[f['id']]['filas']

    ver = {}
    for f in activas:
        for programa in f['ver']:
            ver[programa] = leidas[f['id']]['leido'][:10]
    # soles por dólar según las propias tarifas de JetSMART, que publica cada precio en las dos monedas
    cambio = [r[10]['tc'] for r in filas if r[10].get('tc')]
    return {'actualizado': ahora_lima_iso(), 'filas': filas, 'relampago': relampago, 'ver': ver, 'estado': estado,
            'tc': round(median(cambio), 2) if cambio else 0}


def main():
    datos = armar()
    n = len(datos['filas'])
    if n < MINIMO:
        print(f'FRENO: el catálogo quedaría con {n} filas (mínimo {MINIMO}). No se publica.')
        sys.exit(1)
    if SITIO.exists():
        shutil.rmtree(SITIO)
    SITIO.mkdir()
    sitio = armar_sitio(datos, SITIO)
    guardar_json(SITIO / 'promos.json', {**datos, 'afiliados': sitio['afiliados']})
    print(f'Listo: {n} promos, {len(datos["relampago"])} ofertas relámpago, {sitio["paginas"]} páginas')


if __name__ == '__main__':
    main()
