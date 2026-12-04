# -*- coding: utf-8 -*-
"""Almacenamiento del Reto de Bolsa.

Dos opciones:
- Google Sheets (en producción): si en los secrets hay `gcp_service_account` y `sheet_key`.
- Archivos CSV locales (para probar en la computadora): carpeta `data/` o la variable BOLSA_DATA.
"""
import os
import pandas as pd
import streamlit as st

TABLES = {
    "alumnos": ["usuario", "nombre", "pin", "equipo"],
    "operaciones": ["id", "fecha", "usuario", "tipo", "emisora", "titulos", "precio", "monto", "comision", "justificacion"],
    "config": ["clave", "valor"],
    "precios_manual": ["emisora", "precio", "fecha"],
    "emisoras": ["emisora", "nombre", "sector"],
}
NUMERIC = {"titulos", "precio", "monto", "comision"}


def _secrets():
    try:
        return dict(st.secrets)
    except Exception:
        return {}


def _num(x):
    """Convierte a número aunque venga como texto con formato ("1,853.70", "1853,7", "$1,853.70")."""
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip().replace("$", "").replace(" ", "")
    if not s:
        return 0.0
    if "," in s and "." in s:
        s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".") if len(s.split(",")[-1]) != 3 else s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return 0.0


def _clean(name, df):
    cols = TABLES[name]
    for c in cols:
        if c not in df.columns:
            df[c] = ""
    df = df[cols].copy()
    for c in cols:
        if c in NUMERIC:
            df[c] = df[c].map(_num)
        else:
            df[c] = df[c].fillna("").astype(str)
    return df


class LocalStore:
    kind = "local"

    def __init__(self, folder):
        self.folder = folder
        os.makedirs(folder, exist_ok=True)

    def _path(self, name):
        return os.path.join(self.folder, f"{name}.csv")

    def read(self, name):
        p = self._path(name)
        if not os.path.exists(p):
            return _clean(name, pd.DataFrame(columns=TABLES[name]))
        return _clean(name, pd.read_csv(p, dtype=str, keep_default_na=False))

    def append(self, name, row):
        df = self.read(name)
        df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
        self.write(name, df)

    def write(self, name, df):
        _clean(name, df).to_csv(self._path(name), index=False)


class SheetsStore:
    kind = "sheets"

    def __init__(self, sa_info, key):
        import gspread
        self.gc = gspread.service_account_from_dict(sa_info)
        self.sh = self.gc.open_by_key(key)
        existing = {ws.title: ws for ws in self.sh.worksheets()}
        self.ws = {}
        for name, cols in TABLES.items():
            ws = existing.get(name)
            if ws is None:
                ws = self.sh.add_worksheet(title=name, rows=200, cols=len(cols))
                ws.update([cols], "A1")
            self.ws[name] = ws

    def read(self, name):
        from gspread.utils import ValueRenderOption
        values = self.ws[name].get_all_values(value_render_option=ValueRenderOption.unformatted)
        if not values:
            return _clean(name, pd.DataFrame(columns=TABLES[name]))
        df = pd.DataFrame(values[1:], columns=values[0])
        for c in df.columns:
            if c not in NUMERIC:
                df[c] = df[c].map(lambda v: str(int(v)) if isinstance(v, float) and v.is_integer() else str(v))
        return _clean(name, df)

    def append(self, name, row):
        cols = TABLES[name]
        self.ws[name].append_row([row.get(c, "") for c in cols], value_input_option="RAW")

    def write(self, name, df):
        df = _clean(name, df)
        ws = self.ws[name]
        ws.clear()
        rows = [TABLES[name]] + df.astype(object).values.tolist()
        ws.update(rows, "A1", value_input_option="RAW")


@st.cache_resource
def get_store():
    s = _secrets()
    if "gcp_service_account" in s and "sheet_key" in s:
        return SheetsStore(dict(s["gcp_service_account"]), s["sheet_key"])
    return LocalStore(os.environ.get("BOLSA_DATA", "data"))


@st.cache_data(ttl=15, show_spinner=False)
def read(name):
    return get_store().read(name)


def append(name, row):
    get_store().append(name, row)
    read.clear()


def write(name, df):
    get_store().write(name, df)
    read.clear()


def secret(key, default=None):
    v = _secrets().get(key)
    if v is None:
        v = os.environ.get(key.upper(), default)
    return v
