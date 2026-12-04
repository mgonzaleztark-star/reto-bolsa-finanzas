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

TZ = ZoneInfo("America/Monterrey")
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


def market_open(cfg):
    s = cfg.get("mercado_abierto_hasta", "")
    if not s:
        return False, None
    try:
        until = dt.datetime.fromisoformat(s)
    except ValueError:
        return False, None
    return now() < until, until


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

    t1, t2, t3, t4, t5 = st.tabs(["Mi portafolio", "Operar", "Mi bitácora", "Tabla de posiciones", "Reglas"])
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
        st.warning("El mercado está cerrado. Solo se opera durante la campana de apertura de cada clase.")
        return
    st.success(f"Campana de apertura: puedes operar hasta las {until.strftime('%H:%M')} h.")
    tipo = st.radio("¿Qué quieres hacer?", ["Comprar acciones", "Vender acciones", "Invertir en CETES", "Retirar CETES"], horizontal=True)
    emis = D["emisoras"]
    label = {r["emisora"]: f"{r['emisora']} · {r['nombre']}" for _, r in emis.iterrows()}
    with st.form("f_op", clear_on_submit=True):
        emisora, titulos, monto, precio = None, 0, 0.0, None
        if tipo in ("Comprar acciones", "Vender acciones"):
            opciones = list(label) if tipo == "Comprar acciones" else s["posiciones"]["emisora"].tolist()
            if not opciones:
                st.info("No tienes acciones para vender.")
            emisora = st.selectbox("Emisora", opciones, format_func=lambda e: label.get(e, e))
            precio = prices.get(emisora) if emisora else None
            if emisora:
                st.caption(f"Precio: {money(precio) if precio else 'sin dato'} · fuente: {source.get(emisora, '—')}")
            titulos = st.number_input("Títulos", min_value=0, step=1)
        elif tipo == "Invertir en CETES":
            st.caption(f"Tasa vigente: {fnum(cfg['tasa_cetes']):.2f}% anual (CETES 28 días). Rinden por día invertido.")
            monto = st.number_input("Monto a invertir", min_value=0.0, step=1000.0, format="%.2f")
        else:
            st.caption(f"Retirarás todo lo que tienes en CETES: {money(s['cetes'])}.")
        just = st.text_area("Justificación (obligatoria): ¿por qué tomas esta decisión?", max_chars=300)
        enviar = st.form_submit_button("Enviar operación", type="primary")
    if enviar:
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
        st.toast("Operación registrada en tu bitácora.")
        st.rerun()


def reglas(cfg):
    st.markdown(f"""
- Empiezas con **{money(fnum(cfg['capital_inicial']))}** virtuales. El reto es individual.
- Puedes comprar las emisoras de la lista y **CETES a 28 días** (tasa vigente {fnum(cfg['tasa_cetes']):.2f}% anual). Lo que no inviertes queda en efectivo, sin rendimiento.
- Solo se opera durante la **campana de apertura** de cada miércoles.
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
    t1, t2, t3, t4, t5, t6 = st.tabs(["Campana", "Tabla de posiciones", "Alumnos", "Emisoras y precios", "Ajustes", "Bitácoras"])
    with t1:
        if abierto:
            st.success(f"Mercado ABIERTO hasta las {until.strftime('%H:%M')} h.")
            if st.button("Cerrar la campana ahora", type="primary"):
                set_cfg(mercado_abierto_hasta="")
                st.rerun()
        else:
            st.error("Mercado CERRADO.")
            mins = st.number_input("Minutos de la ventana", 1, 60, 10)
            if st.button("Abrir campana de apertura", type="primary"):
                set_cfg(mercado_abierto_hasta=(now() + dt.timedelta(minutes=int(mins))).isoformat())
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
            if st.form_submit_button("Guardar ajustes"):
                set_cfg(tasa_cetes=tasa, fecha_inicio=ini.isoformat(), capital_inicial=capi, comision_pct=com, limite_emisora_pct=lim)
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
