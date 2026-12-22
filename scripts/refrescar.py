"""Lee cada fuente y guarda data/fuentes/<id>.json solo si el resultado pasa los controles.

Uso: python scripts/refrescar.py            (todas)
     python scripts/refrescar.py interbank  (solo algunas, p. ej. desde la PC)
"""
import json
import re
import sys
from collections import Counter

from comun import DATA, Bloqueada, ahora_lima_iso, guardar_json, hoy_lima, leer_json, locales_conocidos
from fuentes import FUENTES

NOMBRE_RARO = re.compile(r'\.(?:png|jpe?g|webp|svg|gif)$|_|^logo\b|^https?:', re.I)


def motivo(f, hoy):
    """Por qué una fila no debe publicarse («» si está bien)."""
    local, _, tipo, valor, regular, _, vence, detalle = f[:8]
    if vence and vence < hoy:
        return 'vencida'
    # más de 88 % de rebaja casi siempre es una mala lectura: un agregado de S/6 tomado como el precio de la pizza
    if (tipo == 'precio' and regular and valor < regular * 0.12) or (tipo == 'porcentaje' and valor > 80):
        return 'precio imposible'
    if NOMBRE_RARO.search(local) or len(re.sub(r'\W', '', detalle)) < 4:
        return 'sin nombre o detalle claro'
    return ''


def limpiar(filas):
    """(filas que sirven, {motivo: cuántas quedaron fuera})."""
    hoy, vistas, salida, fuera = hoy_lima().isoformat(), set(), [], Counter()
    # varias webs barajan su lista en cada visita: ordenada, el repositorio solo registra lo que de verdad cambió
    for f in sorted(filas, key=lambda f: json.dumps(f, ensure_ascii=False)):
        clave = (f[0], f[1], f[2], f[3], f[7])
        por = 'repetida' if clave in vistas else motivo(f, hoy)
        vistas.add(clave)
        if por:
            fuera[por] += 1
        else:
            salida.append(f)
    return salida, dict(fuera)


def revisar(fuente, filas, previo, historial):
    n = len(filas)
    if n < fuente['minimo']:
        raise RuntimeError(f'solo {n} filas (mínimo {fuente["minimo"]})')
    if fuente.get('relampago'):
        return
    # se compara con lo que seguiría vigente hoy: a fin de mes vencen muchas promos y eso no es una falla
    hoy = hoy_lima().isoformat()
    antes = sum(1 for f in previo['filas'] if not f[6] or f[6] >= hoy) if previo else sum(
        1 for r in leer_json(DATA / 'base.json')['filas'] if fuente['propias'](r))
    # Si esta lectura y al menos otras 2 de los últimos 5 días se parecen (difieren menos de 30 %), la página de verdad
    # trae esa cantidad ahora: así una lectura inflada no congela la fuente para siempre, pero lecturas que no
    # coinciden entre sí (5, 10, 20…) siguen frenándose.
    parecidas = [m for m in historial if min(m, n) >= max(m, n) * 0.7]
    if antes >= 8 and n < antes * 0.5 and len(parecidas) < 3:
        raise RuntimeError(f'bajó de {antes} a {n} filas: probablemente cambió la página')
    if fuente.get('clave'):
        conocidos = locales_conocidos()
        ok = sum(1 for f in filas if f[0] in conocidos)
        if ok < n * 0.5:
            raise RuntimeError(f'solo {ok} de {n} filas corresponden a locales conocidos: la lectura no es confiable')


def main(solo):
    guardado = leer_json(DATA / 'estado.json', {})
    estado = {f['id']: guardado[f['id']] for f in FUENTES if f['id'] in guardado}
    ahora = ahora_lima_iso()
    for fuente in FUENTES:
        if solo and fuente['id'] not in solo:
            continue
        ruta = DATA / 'fuentes' / f'{fuente["id"]}.json'
        previo = leer_json(ruta)
        antes = estado.get(fuente['id'], {})
        # cuántas filas trajo la última lectura de cada día, aunque se haya rechazado
        historial, fuera = antes.get('historial', []), {}
        if antes.get('intento', antes.get('leido', ''))[:10] == ahora[:10]:
            historial = historial[:-1]
        try:
            filas = fuente['leer']()
            if not fuente.get('relampago'):
                filas, fuera = limpiar(filas)
            historial = (historial + [len(filas)])[-5:]
            revisar(fuente, filas, previo, historial)
            guardar_json(ruta, {'id': fuente['id'], 'leido': ahora, 'filas': filas})
            estado[fuente['id']] = {'ok': True, 'filas': len(filas), 'leido': ahora, 'error': '',
                                    'historial': historial, 'fuera': fuera}
            print(f'✔ {fuente["id"]}: {len(filas)} filas' + (f' (fuera: {fuera})' if fuera else ''))
        except Exception as e:  # una fuente caída no debe tumbar a las demás
            estado[fuente['id']] = {'ok': False, 'filas': antes.get('filas', 0), 'leido': antes.get('leido', ''),
                                    'intento': ahora, 'error': str(e)[:300], 'historial': historial,
                                    'bloqueada': isinstance(e, Bloqueada)}
            print(f'✘ {fuente["id"]}: {e}')
    guardar_json(DATA / 'estado.json', estado)


if __name__ == '__main__':
    main(set(sys.argv[1:]))
