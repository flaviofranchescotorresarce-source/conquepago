"""Compara el promos.json nuevo con el del último reporte y escribe reporte.md en español. Sale uno por día."""
import os
from datetime import date, timedelta

from comun import DATA, RAIZ, guardar_json, hoy_lima, leer_json

VUELOS = ('JetSMART', 'SKY Airline')
SIN_AVISO = (*VUELOS, 'Y tú qué planes')  # tarifas de temporada: «vencen» todas juntas a fin de año y taparían las promos


def clave(r):
    return (r[0], r[9], r[7].strip().lower())


def precio(r):
    if r[2] == 'porcentaje':
        return f'{r[3]:g} %'
    if r[2] in ('precio', 'monto'):
        return f"{'US$' if r[10].get('mon') == 'USD' else 'S/'} {r[3]:.2f}"
    return 'beneficio' if r[2] == 'variable' else r[2]


def fuentes_con_problemas(estado):
    fallas = {k: v for k, v in estado.items() if not v.get('ok')}
    if not fallas:
        return []
    L = ['### ⚠️ Fuentes que no se pudieron leer (se mantienen sus datos anteriores)']
    for k, v in fallas.items():
        ultimo = f'último dato bueno: {v.get("leido") or "nunca"}'
        # las que bloquean a GitHub no se arreglan tocando el lector: hay que pedirlas desde una conexión de casa
        L += [f'- **{k}**: {v["error"]}. Prueba desde tu PC: `py scripts/refrescar.py {k}` · {ultimo}' if v.get('bloqueada')
              else f'- **{k}**: {v.get("error", "")} · {ultimo}']
    return L + ['']


def vuelos_baratos(filas, cambio):
    """Los pasajes más baratos que salen de Arequipa y de Lima. SKY publica en dólares: se comparan en soles."""
    L = []
    for codigo, ciudad in (('AQP', 'Arequipa'), ('Lima', 'Lima')):
        vuelos = sorted((r for r in filas if r[9] in VUELOS and r[10].get('ciudad') == codigo),
                        key=lambda r: r[3] * (cambio if r[10].get('mon') == 'USD' else 1))
        L += [f'- {r[7].split(" · ")[0]}: **{precio(r)}** en {r[0]} ({r[8].split(" · ")[0].lower()})' for r in vuelos[:4]]
    return ['### ✈️ Vuelos más baratos hoy'] + L + [''] if L else []


def rebajas_de_tienda(filas):
    """Lo más rebajado de cada tema en farmacias y zapaterías. Los cientos de productos cambian a diario: no van uno por uno."""
    mejor = {}
    for r in filas:
        if r[10].get('prod') and r[4]:
            tema = r[10].get('cat') or 'Proteínas y creatina'  # NutriPoint solo vende eso
            mejor[tema] = min(mejor.get(tema, r), r, key=lambda x: x[3] / x[4])
    L = [f'- {tema}: {r[7]} a **{precio(r)}** (antes S/ {r[4]:.2f}) en {r[0]}' + ('' if r[1] == 'Promo del local' else f' con {r[1]}')
         for tema, r in sorted(mejor.items())]
    return ['### 🛒 Lo más rebajado en farmacia y zapatos'] + L + [''] if L else []


def main():
    nuevo = leer_json(RAIZ / '_site' / 'promos.json')
    viejo = leer_json(DATA / 'publicado.json', {'filas': []})
    hoy = hoy_lima()
    evento = os.environ.get('GITHUB_EVENT_NAME', '')
    # hay varias lecturas al día: el correo sale con la primera, o cuando se corre a mano
    if evento == 'push' or (evento == 'schedule' and viejo.get('actualizado', '')[:10] == hoy.isoformat()):
        print('El reporte de hoy ya salió o no toca: no se escribe otro.')
        return
    a = {clave(r): r for r in viejo['filas'] if not r[10].get('prod')}
    b = {clave(r): r for r in nuevo['filas'] if not r[10].get('prod')}
    en3 = hoy + timedelta(days=3)

    entraron = [b[k] for k in b if k not in a]
    salieron = [a[k] for k in a if k not in b]
    cambiaron = [(a[k], b[k]) for k in b if k in a and k[1] not in VUELOS and (a[k][3], a[k][4]) != (b[k][3], b[k][4])]
    vencen = sorted((r for r in nuevo['filas'] if r[6] and r[9] not in SIN_AVISO and hoy <= date.fromisoformat(r[6]) <= en3),
                    key=lambda r: r[6])
    relampago = [r for r in nuevo['relampago'] if r['f'] >= (hoy - timedelta(days=1)).isoformat()]

    L = [f'## Promos del {hoy.strftime("%d/%m/%Y")}', '',
         f'**{len(nuevo["filas"])} promos** en el catálogo · ofertas relámpago de ayer y hoy: {len(relampago)}.', '']
    L += fuentes_con_problemas(nuevo['estado'])
    if not (entraron or salieron or cambiaron):
        L += ['Sin cambios en el catálogo.', '']
    if relampago:
        L += ['### Relámpago'] + [f'- {r["t"]}: {r["o"]}' + (f' — S/ {r["p"]:.2f}' if r['p'] else '')
                                  + ('' if r['f'] == hoy.isoformat() else ' (ayer)') for r in relampago] + ['']
    L += vuelos_baratos(nuevo['filas'], nuevo.get('tc') or 3.5) + rebajas_de_tienda(nuevo['filas'])
    if entraron:
        L += [f'### Nuevas ({len(entraron)})'] + [f'- {r[0]} · {r[7]} · {precio(r)} ({r[9]})' for r in entraron[:60]] + ['']
    if cambiaron:
        L += [f'### Cambiaron de precio ({len(cambiaron)})'] + [f'- {n[0]} · {n[7]}: {precio(v)} → {precio(n)}' for v, n in cambiaron[:60]] + ['']
    if salieron:
        L += [f'### Ya no aparecen ({len(salieron)})'] + [f'- {r[0]} · {r[7]} ({r[9]})' for r in salieron[:60]] + ['']
    if vencen:
        L += [f'### Vencen en los próximos 3 días ({len(vencen)})'] + [f'- {r[6]} · {r[0]} · {r[7]} · {precio(r)}' for r in vencen[:60]] + ['']

    texto = '\n'.join(L)
    (RAIZ / 'reporte.md').write_text(texto, encoding='utf-8')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write(texto)
    guardar_json(DATA / 'publicado.json', nuevo)
    print(texto)


if __name__ == '__main__':
    main()
