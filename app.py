# -*- coding: utf-8 -*-
"""Reto de Bolsa · Finanzas LAE V. App del curso (Streamlit)."""
import uuid
import datetime as dt
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import storage as db
import market
from logic import (cfg_dict, fnum, portfolio, validate, parse_day,
                   COMPRA, VENTA, CETES_INV, CETES_RET)

TZ = ZoneInfo("America/Mexico_City")
st.set_page_config(page_title="Reto de Bolsa · Finanzas", page_icon="📈", layout="wide")

st.markdown("""
<style>
.block-container {padding-top: 3.2rem;}
.ticker {font-family: 'IBM Plex Mono', ui-monospace, monospace; color:#39FF88; background:#151B22;
         padding:6px 12px; border-radius:4px; font-size:0.85rem; letter-spacing:.04em;}
.abierto {color:#39FF88; font-weight:700;} .cerrado {color:#FF4D4D; font-weight:700;}
div[data-testid="stMetricValue"] {font-family: ui-monospace, monospace; font-size: 1.7rem;}
</style>""", unsafe_allow_html=True)


def now():
    return dt.datetime.now(TZ)


def money(x):
    return f"${x:,.2f}"


def pct(x):
    return f"{x:+.2%}"


# ---------- datos ----------
def load_all():
    if db.read("emisoras").empty:
        db.write("emisoras", pd.DataFrame(market.EMISORAS_INICIALES, columns=["emisora", "nombre", "sector"]))
    return dict(alumnos=db.read("alumnos"), ops=db.read("operaciones"), cfg=cfg_dict(db.read("config")),
                emisoras=db.read("emisoras"), manual=db.read("precios_manual"))


def set_cfg(**kw):
    cfg = db.read("config")
    d = {r["clave"]: r["valor"] for _, r in cfg.iterrows()}
    d.update({k: str(v) for k, v in kw.items()})
    db.write("config", pd.DataFrame(list(d.items()), columns=["clave", "valor"]))


def _hm(s, default):
    try:
        h, m = str(s).split(":")
        return dt.time(int(h), int(m))
    except Exception:
        return default


def _inhabiles(cfg):
    out = set()
    for x in str(cfg.get("dias_inhabiles", "")).replace(";", ",").split(","):
        x = x.strip()
        if x:
            try:
                out.add(dt.date.fromisoformat(x))
            except ValueError:
                pass
    return out


def _dia_habil(cfg, d):
    inicio, fin = parse_day(cfg["fecha_inicio"]), parse_day(cfg["fin_reto"])
    return d.weekday() < 5 and d not in _inhabiles(cfg) and inicio <= d <= fin


def market_open(cfg):
    """(abierto, hasta). Manda la campana manual del docente; luego la suspensión; luego el horario BMV."""
    t = now()
    s = cfg.get("mercado_abierto_hasta", "")
    if s:
        try:
            until = dt.datetime.fromisoformat(s)
            if t < until:
                return True, until
        except ValueError:
            pass
    if cfg.get("suspendido") == "1" or cfg.get("mercado_auto") != "1":
        return False, None
    ap, ci = _hm(cfg["hora_apertura"], dt.time(8, 30)), _hm(cfg["hora_cierre"], dt.time(15, 0))
    if _dia_habil(cfg, t.date()) and ap <= t.time() < ci:
        return True, dt.datetime.combine(t.date(), ci, tzinfo=TZ)
    return False, None


def next_open(cfg):
    """Texto de la próxima apertura automática, o None."""
    if cfg.get("suspendido") == "1" or cfg.get("mercado_auto") != "1":
        return None
    t = now()
    ap = _hm(cfg["hora_apertura"], dt.time(8, 30))
    dias = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
    inicio = parse_day(cfg["fecha_inicio"])
    if inicio > t.date():
        d = inicio
        while not _dia_habil(cfg, d) and d <= parse_day(cfg["fin_reto"]):
            d += dt.timedelta(days=1)
        if _dia_habil(cfg, d):
            return f"abre el {dias[d.weekday()]} {d.day}/{d.month} a las {ap.strftime('%H:%M')}"
        return None
    for k in range(0, 15):
        d = t.date() + dt.timedelta(days=k)
        if _dia_habil(cfg, d) and (k > 0 or t.time() < ap):
            cuando = "hoy" if k == 0 else ("mañana" if k == 1 else f"el {dias[d.weekday()]} {d.day}")
            return f"abre {cuando} a las {ap.strftime('%H:%M')}"
    return None


def ops_semana(ops):
    if ops.empty:
        return 0
    hoy = now().date()
    lunes = hoy - dt.timedelta(days=hoy.weekday())
    return int((pd.to_datetime(ops["fecha"]).dt.date >= lunes).sum())


def ranking(D, prices):
    cap = fnum(D["cfg"]["capital_inicial"], 100000)
    hoy = now().date()
    rows = []
    for _, a in D["alumnos"].iterrows():
        ops = D["ops"][D["ops"]["usuario"] == a["usuario"]]
        s = portfolio(ops, cap, prices, hoy)
        rows.append(dict(Alumno=a["nombre"], Equipo=a["equipo"], Valor=s["total"], Rendimiento=s["rendimiento"],
                         Emisoras=len(s["posiciones"]), Operaciones=len(ops), usuario=a["usuario"]))
    df = pd.DataFrame(rows)
    if len(df):
        df = df.sort_values("Rendimiento", ascending=False).reset_index(drop=True)
        df.index = df.index + 1
    return df


def benchmarks(cfg):
    inicio = parse_day(cfg["fecha_inicio"])
    dias = max((now().date() - inicio).days, 0)
    cetes = fnum(cfg["tasa_cetes"]) / 100 * dias / 360
    ipc = market.ipc_since(inicio.isoformat()) if dias > 0 else 0.0
    return cetes, ipc


def show_ranking(D, prices, highlight=None):
    df = ranking(D, prices)
    cetes, ipc = benchmarks(D["cfg"])
    c1, c2 = st.columns(2)
    c1.metric("CETES desde el inicio (referencia)", pct(cetes))
    c2.metric("Índice S&P/BMV IPC desde el inicio", pct(ipc) if ipc is not None else "sin dato")
    if df.empty:
        st.info("Todavía no hay alumnos registrados.")
        return
    show = df.drop(columns=["usuario"]).copy()
    show["Valor"] = show["Valor"].map(money)
    show["Le gana a CETES"] = df["Rendimiento"].map(lambda r: "✔" if r > cetes else "")
    show["Rendimiento"] = df["Rendimiento"].map(pct)
    st.dataframe(show, use_container_width=True)
    if highlight is not None:
        pos = df.index[df["usuario"] == highlight]
        if len(pos):
            st.caption(f"Vas en el lugar {pos[0]} de {len(df)}.")


# ---------- vistas del alumno ----------
def view_alumno(D, user):
    cfg = D["cfg"]
    prices, source, failed = market.current_prices(D["emisoras"], D["manual"])
    cap = fnum(cfg["capital_inicial"], 100000)
    ops = D["ops"][D["ops"]["usuario"] == user["usuario"]]
    s = portfolio(ops, cap, prices, now().date())
    abierto, until = market_open(cfg)

    st.markdown(f"<span class='ticker'>RETO DE BOLSA · {user['nombre'].upper()} · "
                f"{'MERCADO ' + ('ABIERTO' if abierto else 'CERRADO')}</span>", unsafe_allow_html=True)
    st.write("")
    m = st.columns(4)
    m[0].metric("Valor total", money(s["total"]), pct(s["rendimiento"]))
    m[1].metric("Efectivo", money(s["efectivo"]))
    m[2].metric("Acciones", money(s["acciones"]))
    m[3].metric("CETES", money(s["cetes"]))

    t1, t2, t0, t3, t4, t5 = st.tabs(["Mi portafolio", "Operar", "Mercado", "Mi bitácora", "Tabla de posiciones", "Reglas"])
    with t0:
        mercado(D, prices)
    with t1:
        if s["posiciones"].empty:
            st.info("Aún no tienes acciones. Cuando la campana de apertura esté abierta, ve a la pestaña Operar.")
        else:
            p = s["posiciones"].copy()
            p["peso"] = p["valor"] / s["total"]
            p = p.rename(columns={"emisora": "Emisora", "titulos": "Títulos", "costo_promedio": "Costo promedio",
                                  "precio": "Precio actual", "valor": "Valor", "ganancia": "Ganancia",
                                  "ganancia_pct": "Ganancia %", "peso": "Peso en portafolio"})
            st.dataframe(p.style.format({"Costo promedio": money, "Precio actual": money, "Valor": money,
                                         "Ganancia": money, "Ganancia %": "{:+.2%}", "Peso en portafolio": "{:.1%}"}),
                         use_container_width=True, hide_index=True)
            st.bar_chart(p.set_index("Emisora")["Peso en portafolio"])
        st.caption(f"Comisiones pagadas en total: {money(s['comisiones'])}. CETES invertidos: {money(s['cetes_invertido'])}.")
    with t2:
        operar(D, user, s, prices, source, failed, abierto, until)
    with t3:
        if ops.empty:
            st.info("Tu bitácora está vacía.")
        else:
            b = ops.sort_values("fecha", ascending=False)[["fecha", "tipo", "emisora", "titulos", "precio", "monto", "comision", "justificacion"]]
            st.dataframe(b, use_container_width=True, hide_index=True)
    with t4:
        show_ranking(D, prices, highlight=user["usuario"])
    with t5:
        reglas(cfg)


def operar(D, user, s, prices, source, failed, abierto, until):
    cfg = D["cfg"]
    if not abierto:
        prox = next_open(cfg)
        st.warning("El mercado está cerrado" + (f": {prox}." if prox else ".") +
                   " Se opera de lunes a viernes en horario de la BMV. Mientras, revisa la pestaña Mercado para preparar tus decisiones.")
        return
    st.success(f"Mercado abierto: puedes operar hasta las {until.strftime('%H:%M')} h.")
    tope = int(fnum(cfg.get("max_ops_semana", 0)))
    mis_ops = D["ops"][D["ops"]["usuario"] == user["usuario"]]
    hechas = ops_semana(mis_ops)
    if tope:
        st.caption(f"Operaciones esta semana: {hechas} de {tope}.")
        if hechas >= tope:
            st.info("Ya usaste tus operaciones de esta semana. El lunes se reinicia el contador.")
            return
    n = st.session_state.get("op_n", 0)  # cambia tras cada operación para limpiar los campos
    tipo = st.radio("¿Qué quieres hacer?", ["Comprar acciones", "Vender acciones", "Invertir en CETES", "Retirar CETES"],
                    horizontal=True, key=f"tipo_{n}")
    emis = D["emisoras"]
    label = {r["emisora"]: f"{r['emisora']} · {r['nombre']}" for _, r in emis.iterrows()}
    com_pct = fnum(cfg["comision_pct"]) / 100
    emisora, titulos, monto, precio = None, 0, 0.0, None
    if tipo in ("Comprar acciones", "Vender acciones"):
        opciones = list(label) if tipo == "Comprar acciones" else s["posiciones"]["emisora"].tolist()
        if not opciones:
            st.info("No tienes acciones para vender.")
            return
        emisora = st.selectbox("Emisora", opciones, format_func=lambda e: label.get(e, e), key=f"emi_{n}")
        precio = prices.get(emisora)
        held = s["posiciones"]
        tenencia = int(held.loc[held["emisora"] == emisora, "titulos"].sum()) if len(held) else 0
        c1, c2 = st.columns(2)
        c1.metric("Precio por acción", money(precio) if precio else "sin dato")
        c2.metric("Ya tienes", f"{tenencia} títulos")
        st.caption(f"Fuente del precio: {source.get(emisora, '—')}")
        titulos = st.number_input("Títulos", min_value=0, step=1, key=f"tit_{n}")
        if precio and titulos:
            importe = titulos * precio
            com = importe * com_pct
            if tipo == "Comprar acciones":
                st.info(f"Importe {money(importe)} + comisión {money(com)} = **total a pagar {money(importe + com)}**. "
                        f"Te quedaría {money(s['efectivo'] - importe - com)} en efectivo.")
            else:
                st.info(f"Importe {money(importe)} − comisión {money(com)} = **recibirías {money(importe - com)}** en efectivo.")
        if precio and tipo == "Comprar acciones":
            lim = fnum(cfg["limite_emisora_pct"]) / 100
            valor_actual = float(held.loc[held["emisora"] == emisora, "valor"].sum()) if len(held) else 0.0
            por_limite = max(int((lim * s["total"] - valor_actual) // precio), 0)
            por_efectivo = max(int(s["efectivo"] // (precio * (1 + com_pct))), 0)
            st.caption(f"Máximo que puedes comprar: {min(por_limite, por_efectivo)} títulos "
                       f"(por efectivo {por_efectivo}, por el límite de {lim:.0%} {por_limite}).")
    elif tipo == "Invertir en CETES":
        st.caption(f"Tasa vigente: {fnum(cfg['tasa_cetes']):.2f}% anual (CETES 28 días). Rinden por día invertido.")
        monto = st.number_input("Monto a invertir", min_value=0.0, step=1000.0, format="%.2f", key=f"mon_{n}")
        if monto:
            st.info(f"En 28 días generarían unos {money(monto * fnum(cfg['tasa_cetes']) / 100 * 28 / 360)}. "
                    f"Te quedaría {money(s['efectivo'] - monto)} en efectivo.")
    else:
        st.caption(f"Retirarás todo lo que tienes en CETES: {money(s['cetes'])}.")
    just = st.text_area("Justificación (obligatoria): ¿por qué tomas esta decisión?", max_chars=300, key=f"jus_{n}")
    if st.button("Enviar operación", type="primary", key=f"env_{n}"):
        abierto, _ = market_open(cfg_dict(db.get_store().read("config")))
        if not abierto:
            st.error("La campana ya cerró. La operación no se registró.")
            return
        t = {"Comprar acciones": COMPRA, "Vender acciones": VENTA, "Invertir en CETES": CETES_INV, "Retirar CETES": CETES_RET}[tipo]
        ok, msg, op = validate(t, s, cfg, emisora=emisora, titulos=titulos, precio=precio, monto=monto, justificacion=just)
        if not ok:
            st.error(msg)
            return
        op.update(id=uuid.uuid4().hex[:10], fecha=now().strftime("%Y-%m-%d %H:%M:%S"),
                  usuario=user["usuario"], justificacion=just.strip())
        db.append("operaciones", op)
        st.session_state.op_n = n + 1
        st.toast("Operación registrada en tu bitácora.")
        st.rerun()


def mercado(D, prices):
    emis = D["emisoras"]
    tabla = market.market_table(tuple(sorted(emis["emisora"].tolist())))
    df = emis.merge(tabla, on="emisora", how="left")
    df["precio"] = df["emisora"].map(prices).fillna(df["precio"])
    show = pd.DataFrame({"Emisora": df["emisora"], "Empresa": df["nombre"], "Sector": df["sector"],
                         "Precio": df["precio"], "Hoy": df["dia"], "Último mes": df["mes"]})
    st.dataframe(show.style.format({"Precio": lambda v: money(v) if pd.notna(v) else "sin dato",
                                    "Hoy": lambda v: f"{v:+.2%}" if pd.notna(v) else "—",
                                    "Último mes": lambda v: f"{v:+.2%}" if pd.notna(v) else "—"})
                 .map(lambda v: "color:#39FF88" if isinstance(v, float) and v > 0 else
                      ("color:#FF4D4D" if isinstance(v, float) and v < 0 else ""), subset=["Hoy", "Último mes"]),
                 use_container_width=True, hide_index=True)
    st.caption("Precios con retraso de unos 15 minutos. \"Hoy\" compara contra el cierre anterior.")
    st.markdown("**Gráfica histórica**")
    c1, c2 = st.columns([3, 2])
    opciones = ["^MXX"] + emis["emisora"].tolist()
    nombres = {"^MXX": "Índice S&P/BMV IPC"} | {r["emisora"]: f"{r['emisora']} · {r['nombre']}" for _, r in emis.iterrows()}
    e = c1.selectbox("Emisora o índice", opciones, format_func=lambda x: nombres.get(x, x), key="graf_e")
    per = c2.radio("Periodo", ["1mo", "3mo", "6mo", "1y", "2y"], index=2, horizontal=True, key="graf_p",
                   format_func=lambda x: {"1mo": "1 mes", "3mo": "3 meses", "6mo": "6 meses", "1y": "1 año", "2y": "2 años"}[x])
    h = market.history(e, per)
    if h is None or len(h) < 2:
        st.info("No hay datos históricos para esta emisora en este momento.")
    else:
        import altair as alt
        fmt = (lambda v: f"{v:,.0f} pts") if e.startswith("^") else money
        cambio = h.iloc[-1] / h.iloc[0] - 1
        m1, m2, m3 = st.columns(3)
        m1.metric("Último", fmt(float(h.iloc[-1])), f"{cambio:+.2%} en el periodo")
        m2.metric("Máximo del periodo", fmt(float(h.max())))
        m3.metric("Mínimo del periodo", fmt(float(h.min())))
        g = pd.DataFrame({"Fecha": pd.to_datetime(h.index), "Precio": h.values})
        chart = alt.Chart(g).mark_line(color="#39FF88", strokeWidth=2).encode(
            x=alt.X("Fecha:T", title=None),
            y=alt.Y("Precio:Q", title=None, scale=alt.Scale(zero=False)),
            tooltip=[alt.Tooltip("Fecha:T", format="%d %b %Y"), alt.Tooltip("Precio:Q", format=",.2f")],
        ).properties(height=320)
        st.altair_chart(chart, use_container_width=True)


def reglas(cfg):
    st.markdown(f"""
- Empiezas con **{money(fnum(cfg['capital_inicial']))}** virtuales. El reto es individual.
- Puedes comprar las emisoras de la lista y **CETES a 28 días** (tasa vigente {fnum(cfg['tasa_cetes']):.2f}% anual). Lo que no inviertes queda en efectivo, sin rendimiento.
- Se opera de **lunes a viernes de {cfg['hora_apertura']} a {cfg['hora_cierre']} h** (horario de la BMV, hora del centro). Fines de semana y días inhábiles, cerrado. El reto termina el {cfg['fin_reto']}.
- Cada compra o venta de acciones paga **{fnum(cfg['comision_pct']):.2f}% de comisión**.
- Máximo **{fnum(cfg['limite_emisora_pct']):.0f}%** de tu portafolio en una sola emisora.
- Toda operación necesita una **justificación**: tu bitácora cuenta más que la suerte.
- Puntos extra: bitácora completa e informe final (+0.5); 1º, 2º y 3º lugar en rendimiento (+0.5, +0.3, +0.2), solo si le ganan a CETES.
""")


# ---------- vista del docente ----------
def view_admin(D):
    cfg = D["cfg"]
    prices, source, failed = market.current_prices(D["emisoras"], D["manual"])
    abierto, until = market_open(cfg)
    st.markdown("<span class='ticker'>RETO DE BOLSA · PANEL DEL DOCENTE</span>", unsafe_allow_html=True)
    st.write("")
    store = db.get_store()
    if store.kind == "local":
        st.caption("Modo de prueba: los datos se guardan en archivos locales, no en Google Sheets.")
    t1, t2, t3, t4, t5, t6 = st.tabs(["Mercado", "Tabla de posiciones", "Alumnos", "Emisoras y precios", "Ajustes", "Bitácoras"])
    with t1:
        if abierto:
            st.success(f"Mercado ABIERTO hasta las {until.strftime('%H:%M')} h.")
        else:
            prox = next_open(cfg)
            st.error("Mercado CERRADO" + (f" · {prox}" if prox else "") + ".")
        auto = st.toggle("Mercado automático (lunes a viernes en horario BMV)", value=cfg.get("mercado_auto") == "1")
        if auto != (cfg.get("mercado_auto") == "1"):
            set_cfg(mercado_auto="1" if auto else "0")
            st.rerun()
        if cfg.get("suspendido") == "1":
            st.warning("El mercado automático está SUSPENDIDO.")
            if st.button("Reanudar el mercado automático"):
                set_cfg(suspendido="0")
                st.rerun()
        elif st.button("Suspender el mercado (cierra hasta que lo reanudes)"):
            set_cfg(suspendido="1", mercado_abierto_hasta="")
            st.rerun()
        st.markdown("**Abrir en clase o fuera de horario**")
        c1, c2 = st.columns([1, 2])
        mins = c1.number_input("Minutos", 1, 600, 10)
        if c2.button("Abrir ventana de operación ahora"):
            set_cfg(mercado_abierto_hasta=(now() + dt.timedelta(minutes=int(mins))).isoformat())
            st.rerun()
        if cfg.get("mercado_abierto_hasta"):
            if st.button("Cerrar la ventana manual"):
                set_cfg(mercado_abierto_hasta="")
                st.rerun()
        if failed:
            st.warning("Sin precio para: " + ", ".join(failed) + ". Captúralos en Emisoras y precios.")
    with t2:
        show_ranking(D, prices)
    with t3:
        st.caption("Agrega una fila por alumno. El usuario y el PIN son los que el alumno usará para entrar.")
        ed = st.data_editor(D["alumnos"], num_rows="dynamic", use_container_width=True, hide_index=True,
                            column_config={"pin": st.column_config.TextColumn("pin", help="4 a 6 dígitos")})
        if st.button("Guardar alumnos"):
            ed = ed[ed["usuario"].astype(str).str.strip() != ""].copy()
            ed["usuario"] = ed["usuario"].astype(str).str.strip().str.lower()
            if ed["usuario"].duplicated().any():
                st.error("Hay usuarios repetidos.")
            else:
                db.write("alumnos", ed)
                st.success("Alumnos guardados.")
    with t4:
        st.markdown("**Emisoras disponibles** (clave como aparece en la BMV)")
        ee = st.data_editor(D["emisoras"], num_rows="dynamic", use_container_width=True, hide_index=True)
        if st.button("Guardar emisoras"):
            ee = ee[ee["emisora"].astype(str).str.strip() != ""].copy()
            ee["emisora"] = ee["emisora"].astype(str).str.strip().str.upper()
            db.write("emisoras", ee)
            market.yahoo_prices.clear()
            st.success("Emisoras guardadas.")
        st.markdown("**Precios vigentes**")
        pv = pd.DataFrame([dict(emisora=e, precio=prices.get(e), fuente=source.get(e, "sin dato"))
                           for e in D["emisoras"]["emisora"]])
        st.dataframe(pv, use_container_width=True, hide_index=True)
        st.markdown("**Precio manual** (sustituye al de la BMV; úsalo si una emisora sale sin dato o para congelar la valuación final)")
        c1, c2, c3 = st.columns([2, 1, 1])
        e = c1.selectbox("Emisora", D["emisoras"]["emisora"].tolist(), key="pm_e")
        p = c2.number_input("Precio", min_value=0.0, step=0.01, format="%.2f", key="pm_p")
        if c3.button("Guardar precio"):
            m = D["manual"][D["manual"]["emisora"] != e]
            m = pd.concat([m, pd.DataFrame([dict(emisora=e, precio=p, fecha=now().strftime("%Y-%m-%d"))])])
            db.write("precios_manual", m)
            st.rerun()
        if len(D["manual"]):
            st.dataframe(D["manual"], hide_index=True)
            if st.button("Borrar todos los precios manuales"):
                db.write("precios_manual", D["manual"].iloc[0:0])
                st.rerun()
        if st.button("Congelar valuación final con los precios actuales"):
            snap = pd.DataFrame([dict(emisora=k, precio=v, fecha=now().strftime("%Y-%m-%d")) for k, v in prices.items()])
            db.write("precios_manual", snap)
            set_cfg(mercado_abierto_hasta="")
            st.success("Precios congelados. Desde ahora la tabla no cambia.")
        if st.button("Actualizar precios de la BMV"):
            market.yahoo_prices.clear()
            st.rerun()
    with t5:
        with st.form("f_ajustes"):
            tasa = st.number_input("Tasa de CETES 28 días (% anual, última subasta)", value=fnum(cfg["tasa_cetes"]), step=0.05, format="%.2f")
            ini = st.date_input("Fecha de inicio del reto", value=parse_day(cfg["fecha_inicio"]))
            capi = st.number_input("Capital inicial", value=fnum(cfg["capital_inicial"]), step=10000.0)
            com = st.number_input("Comisión por operación (%)", value=fnum(cfg["comision_pct"]), step=0.05, format="%.2f")
            lim = st.number_input("Límite por emisora (% del portafolio)", value=fnum(cfg["limite_emisora_pct"]), step=5.0)
            fin = st.date_input("Último día para operar", value=parse_day(cfg["fin_reto"]))
            c1, c2 = st.columns(2)
            hap = c1.text_input("Hora de apertura (HH:MM)", cfg["hora_apertura"])
            hci = c2.text_input("Hora de cierre (HH:MM)", cfg["hora_cierre"])
            inh = st.text_input("Días inhábiles (AAAA-MM-DD separados por comas)", cfg["dias_inhabiles"])
            tope = st.number_input("Máximo de operaciones por semana por alumno (0 = sin límite)", min_value=0,
                                   value=int(fnum(cfg["max_ops_semana"])), step=1)
            if st.form_submit_button("Guardar ajustes"):
                set_cfg(tasa_cetes=tasa, fecha_inicio=ini.isoformat(), capital_inicial=capi, comision_pct=com,
                        limite_emisora_pct=lim, fin_reto=fin.isoformat(), hora_apertura=hap.strip(),
                        hora_cierre=hci.strip(), dias_inhabiles=inh.strip(), max_ops_semana=int(tope))
                st.success("Ajustes guardados.")
        st.caption("Si cambias la tasa de CETES, aplica a las inversiones nuevas; las que ya existen conservan su tasa.")
    with t6:
        ops = D["ops"].merge(D["alumnos"][["usuario", "nombre"]], on="usuario", how="left")
        quien = st.selectbox("Alumno", ["Todos"] + D["alumnos"]["nombre"].tolist())
        if quien != "Todos":
            ops = ops[ops["nombre"] == quien]
        st.dataframe(ops.sort_values("fecha", ascending=False), use_container_width=True, hide_index=True)
        st.download_button("Descargar bitácoras (CSV)", ops.to_csv(index=False).encode("utf-8-sig"),
                           "bitacoras_reto_bolsa.csv", "text/csv")


# ---------- entrada ----------
def login(D):
    st.title("📈 Reto de Bolsa")
    st.caption("Finanzas · LAE V · Enero–abril 2027")
    c1, c2 = st.columns(2)
    with c1, st.form("f_login"):
        st.subheader("Alumno")
        u = st.text_input("Usuario").strip().lower()
        p = st.text_input("PIN", type="password")
        if st.form_submit_button("Entrar", type="primary"):
            a = D["alumnos"][(D["alumnos"]["usuario"].str.lower() == u) & (D["alumnos"]["pin"] == p.strip())]
            if len(a):
                st.session_state.user = a.iloc[0].to_dict()
                st.rerun()
            st.error("Usuario o PIN incorrecto.")
    with c2, st.form("f_admin"):
        st.subheader("Docente")
        pw = st.text_input("Contraseña", type="password")
        if st.form_submit_button("Entrar"):
            real = db.secret("admin_password")
            if real and pw == real:
                st.session_state.admin = True
                st.rerun()
            st.error("Contraseña incorrecta." if real else "Falta configurar admin_password en los secrets.")


def main():
    D = load_all()
    with st.sidebar:
        st.markdown("### Reto de Bolsa")
        abierto, until = market_open(D["cfg"])
        st.markdown(f"Mercado: <span class='{'abierto' if abierto else 'cerrado'}'>"
                    f"{'ABIERTO hasta ' + until.strftime('%H:%M') if abierto else 'CERRADO'}</span>",
                    unsafe_allow_html=True)
        nxt = None if abierto else next_open(D["cfg"])
        if nxt:
            st.caption(nxt.capitalize())
        if st.button("Actualizar"):
            db.read.clear()
            st.rerun()
        if st.session_state.get("user") or st.session_state.get("admin"):
            if st.button("Salir"):
                st.session_state.clear()
                st.rerun()
    if st.session_state.get("admin"):
        view_admin(D)
    elif st.session_state.get("user"):
        view_alumno(D, st.session_state.user)
    else:
        login(D)


main()
