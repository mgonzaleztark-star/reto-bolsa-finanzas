# -*- coding: utf-8 -*-
"""Reglas del Reto de Bolsa: estado del portafolio y validación de operaciones."""
import datetime as dt
import pandas as pd

DEFAULTS = {
    "capital_inicial": "100000",
    "comision_pct": "0.25",
    "limite_emisora_pct": "40",
    "tasa_cetes": "6.25",
    "fecha_inicio": "2027-01-13",
    "mercado_abierto_hasta": "",
    "mercado_auto": "1",
    "suspendido": "0",
    "hora_apertura": "08:30",
    "hora_cierre": "15:00",
    "fin_reto": "2027-03-24",
    "dias_inhabiles": "2027-01-01,2027-02-01,2027-03-15,2027-03-25,2027-03-26",
    "max_ops_semana": "0",
    "min_justificacion": "15",
}

COMPRA, VENTA, CETES_INV, CETES_RET = "COMPRA", "VENTA", "CETES_INV", "CETES_RET"


def cfg_dict(config_df):
    d = dict(DEFAULTS)
    for _, r in config_df.iterrows():
        if r["clave"]:
            d[r["clave"]] = r["valor"]
    return d


def fnum(x, default=0.0):
    try:
        return float(str(x).replace(",", ""))
    except Exception:
        return default


def parse_day(s):
    return dt.date.fromisoformat(str(s)[:10])


def cetes_value(monto, tasa_pct, desde, hoy):
    dias = max((hoy - desde).days, 0)
    return monto * (1 + tasa_pct / 100 * dias / 360)


def portfolio(ops, capital, prices, hoy):
    """Estado de un alumno a partir de sus operaciones (en orden)."""
    cash = capital
    pos = {}  # emisora -> [titulos, costo_total]
    lots = []  # (monto, tasa, fecha)
    comisiones = 0.0
    for _, o in ops.sort_values("fecha").iterrows():
        t, e, n, m, c = o["tipo"], o["emisora"], o["titulos"], o["monto"], o["comision"]
        comisiones += c
        if t == COMPRA:
            cash -= m + c
            p = pos.setdefault(e, [0.0, 0.0])
            p[0] += n
            p[1] += m + c
        elif t == VENTA:
            cash += m - c
            p = pos.setdefault(e, [0.0, 0.0])
            if p[0] > 0:
                p[1] -= p[1] * n / p[0]
            p[0] -= n
            if p[0] <= 1e-9:
                pos.pop(e)
        elif t == CETES_INV:
            cash -= m
            lots.append((m, o["precio"], parse_day(o["fecha"])))
        elif t == CETES_RET:
            cash += m
            lots = []
    rows = []
    for e, (n, costo) in pos.items():
        precio = prices.get(e)
        valor = n * precio if precio is not None else costo
        rows.append(dict(emisora=e, titulos=int(round(n)), costo_promedio=costo / n if n else 0,
                         precio=precio, valor=valor, ganancia=valor - costo,
                         ganancia_pct=(valor / costo - 1) if costo else 0))
    posdf = pd.DataFrame(rows, columns=["emisora", "titulos", "costo_promedio", "precio", "valor", "ganancia", "ganancia_pct"])
    cetes = sum(cetes_value(m, r, f, hoy) for m, r, f in lots)
    acciones = float(posdf["valor"].sum()) if len(posdf) else 0.0
    total = cash + acciones + cetes
    return dict(efectivo=cash, acciones=acciones, cetes=cetes, cetes_invertido=sum(m for m, _, _ in lots),
                total=total, rendimiento=total / capital - 1, posiciones=posdf, comisiones=comisiones)


def validate(tipo, st_, cfg, emisora=None, titulos=0, precio=None, monto=0.0, justificacion=""):
    """Devuelve (ok, mensaje, operación calculada)."""
    minj = int(fnum(cfg["min_justificacion"], 15))
    if len(justificacion.strip()) < minj:
        return False, f"Escribe una justificación de al menos {minj} caracteres. ¿Por qué tomas esta decisión?", None
    com_pct = fnum(cfg["comision_pct"]) / 100
    lim = fnum(cfg["limite_emisora_pct"]) / 100
    if tipo in (COMPRA, VENTA):
        if precio is None or precio <= 0:
            return False, "No hay precio disponible para esta emisora. Avísale al docente.", None
        titulos = int(titulos)
        if titulos < 1:
            return False, "Indica cuántos títulos (acciones) quieres operar.", None
        importe = titulos * precio
        com = round(importe * com_pct, 2)
        held = st_["posiciones"]
        tenencia = int(held.loc[held["emisora"] == emisora, "titulos"].sum()) if len(held) else 0
        if tipo == COMPRA:
            if importe + com > st_["efectivo"] + 1e-6:
                return False, f"No te alcanza: necesitas ${importe + com:,.2f} y tienes ${st_['efectivo']:,.2f} en efectivo.", None
            valor_actual = float(held.loc[held["emisora"] == emisora, "valor"].sum()) if len(held) else 0.0
            total_despues = st_["total"] - com
            if (valor_actual + importe) > lim * total_despues + 1e-6:
                maximo = max(int((lim * total_despues - valor_actual) // precio), 0)
                return False, f"Rebasarías el límite de {lim:.0%} de tu portafolio en una sola emisora. Puedes comprar como máximo {maximo} títulos.", None
        else:
            if titulos > tenencia:
                return False, f"Solo tienes {tenencia} títulos de {emisora}.", None
        return True, "", dict(tipo=tipo, emisora=emisora, titulos=titulos, precio=round(precio, 4),
                              monto=round(importe, 2), comision=com)
    if tipo == CETES_INV:
        monto = round(float(monto), 2)
        if monto < 100:
            return False, "La inversión mínima en CETES es de $100.", None
        if monto > st_["efectivo"] + 1e-6:
            return False, f"Solo tienes ${st_['efectivo']:,.2f} en efectivo.", None
        return True, "", dict(tipo=tipo, emisora="CETES28", titulos=0, precio=fnum(cfg["tasa_cetes"]),
                              monto=monto, comision=0.0)
    if tipo == CETES_RET:
        if st_["cetes"] <= 0:
            return False, "No tienes dinero en CETES.", None
        return True, "", dict(tipo=tipo, emisora="CETES28", titulos=0, precio=0.0,
                              monto=round(st_["cetes"], 2), comision=0.0)
    return False, "Operación desconocida.", None
