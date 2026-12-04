# -*- coding: utf-8 -*-
"""Precios de la BMV (Yahoo Finance, con retraso) y respaldo manual."""
import os
import hashlib
import datetime as dt
import pandas as pd
import streamlit as st

IPC = "^MXX"

EMISORAS_INICIALES = [
    ("AMXB", "América Móvil", "Telecomunicaciones"),
    ("WALMEX", "Walmart de México", "Autoservicio"),
    ("FEMSAUBD", "FEMSA", "Bebidas y comercio"),
    ("GFNORTEO", "Banorte", "Bancos"),
    ("GMEXICOB", "Grupo México", "Minería"),
    ("CEMEXCPO", "Cemex", "Construcción"),
    ("BIMBOA", "Grupo Bimbo", "Alimentos"),
    ("ALSEA", "Alsea", "Restaurantes"),
    ("GRUMAB", "Gruma", "Alimentos"),
    ("KIMBERA", "Kimberly-Clark de México", "Consumo"),
    ("AC", "Arca Continental", "Bebidas"),
    ("LIVEPOLC-1", "Liverpool", "Tiendas departamentales"),
    ("GAPB", "Grupo Aeroportuario del Pacífico", "Aeropuertos"),
    ("ASURB", "Grupo Aeroportuario del Sureste", "Aeropuertos"),
    ("OMAB", "OMA (aeropuertos)", "Aeropuertos"),
    ("KOFUBL", "Coca-Cola FEMSA", "Bebidas"),
    ("PINFRA", "Pinfra", "Infraestructura"),
    ("BBAJIOO", "Banco del Bajío", "Bancos"),
    ("CHDRAUIB", "Chedraui", "Autoservicio"),
    ("VESTA", "Vesta", "Inmobiliario industrial"),
]


def yahoo(emisora):
    return emisora if emisora.startswith("^") else f"{emisora}.MX"


def _mock_price(emisora, day=None):
    h = int(hashlib.md5(emisora.encode()).hexdigest(), 16)
    base = 20 + h % 180
    day = day or dt.date.today()
    drift = ((day.toordinal() * 7 + h) % 21 - 10) / 100
    return round(base * (1 + drift), 2)


MOCK = os.environ.get("BOLSA_MOCK_PRICES") == "1"


@st.cache_data(ttl=300, show_spinner="Consultando precios de la BMV…")
def yahoo_prices(emisoras: tuple):
    """Último precio disponible por emisora. Devuelve (precios, fallidas)."""
    if MOCK:
        return {e: _mock_price(e) for e in emisoras}, []
    import yfinance as yf
    out, failed = {}, []
    if not emisoras:
        return out, failed
    try:
        data = yf.download([yahoo(e) for e in emisoras], period="7d", interval="1d",
                           progress=False, auto_adjust=False, group_by="ticker", threads=True)
    except Exception:
        return {}, list(emisoras)
    for e in emisoras:
        try:
            try:
                s = data[yahoo(e)]["Close"]
            except KeyError:
                s = data["Close"]
            if isinstance(s, pd.DataFrame):
                s = s.iloc[:, 0]
            s = s.dropna()
            if len(s):
                out[e] = float(s.iloc[-1])
            else:
                failed.append(e)
        except Exception:
            failed.append(e)
    return out, failed


@st.cache_data(ttl=3600, show_spinner=False)
def ipc_since(start: str):
    """Rendimiento del índice S&P/BMV IPC desde la fecha de inicio (None si no hay datos)."""
    if MOCK:
        return 0.021
    try:
        import yfinance as yf
        h = yf.download(IPC, start=start, progress=False, auto_adjust=False)["Close"]
        if isinstance(h, pd.DataFrame):
            h = h.iloc[:, 0]
        h = h.dropna()
        if len(h) < 2:
            return None
        return float(h.iloc[-1] / h.iloc[0] - 1)
    except Exception:
        return None


def current_prices(emisoras_df, manual_df):
    """Precios vigentes: el precio manual del docente manda sobre Yahoo."""
    emis = tuple(sorted(emisoras_df["emisora"].tolist()))
    prices, failed = yahoo_prices(emis)
    prices = dict(prices)
    source = {e: "BMV (retraso ~15 min)" for e in prices}
    for _, r in manual_df.iterrows():
        if r["emisora"] and float(r["precio"]) > 0:
            prices[r["emisora"]] = float(r["precio"])
            source[r["emisora"]] = f"Manual ({r['fecha']})"
    failed = [e for e in failed if e not in prices]
    return prices, source, failed


def _mock_series(emisora, days):
    end = dt.date.today()
    idx = pd.bdate_range(end=end, periods=days)
    vals = [_mock_price(emisora, d.date()) for d in idx]
    return pd.Series(vals, index=idx)


@st.cache_data(ttl=900, show_spinner="Cargando el mercado…")
def market_table(emisoras: tuple):
    """Precio, cambio del día y cambio de 1 mes por emisora."""
    rows = []
    if MOCK:
        closes = {e: _mock_series(e, 25) for e in emisoras}
    else:
        import yfinance as yf
        closes = {}
        try:
            data = yf.download([yahoo(e) for e in emisoras], period="1mo", interval="1d",
                               progress=False, auto_adjust=False, group_by="ticker", threads=True)
            for e in emisoras:
                try:
                    try:
                        s = data[yahoo(e)]["Close"]
                    except KeyError:
                        s = data["Close"]
                    if isinstance(s, pd.DataFrame):
                        s = s.iloc[:, 0]
                    closes[e] = s.dropna()
                except Exception:
                    pass
        except Exception:
            pass
    for e in emisoras:
        s = closes.get(e)
        if s is None or len(s) < 2:
            rows.append(dict(emisora=e, precio=None, dia=None, mes=None))
            continue
        rows.append(dict(emisora=e, precio=float(s.iloc[-1]), dia=float(s.iloc[-1] / s.iloc[-2] - 1),
                         mes=float(s.iloc[-1] / s.iloc[0] - 1)))
    return pd.DataFrame(rows)


@st.cache_data(ttl=3600, show_spinner="Cargando la gráfica…")
def history(emisora: str, period: str):
    """Serie de precios de cierre para graficar."""
    days = {"1mo": 22, "3mo": 64, "6mo": 128, "1y": 252, "2y": 504}[period]
    if MOCK:
        return _mock_series(emisora, days)
    try:
        import yfinance as yf
        h = yf.download(yahoo(emisora), period=period, interval="1d", progress=False, auto_adjust=False)["Close"]
        if isinstance(h, pd.DataFrame):
            h = h.iloc[:, 0]
        return h.dropna()
    except Exception:
        return pd.Series(dtype=float)
