# comloader.py
from __future__ import annotations

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


def get_engine() -> Engine:
    DB_USER = "postgres"
    DB_PASS = "admin"
    DB_HOST = "localhost"
    DB_PORT = "5432"
    DB_NAME = "pruebaS"  # asegúrate que exista EXACTO así

    url = f"postgresql+psycopg://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    return create_engine(url, future=True)


def read_excel_clean(path: str) -> pd.DataFrame:
    # Lee TODO como texto para no dañar RUC/telefonos con Excel
    df = pd.read_excel(path, engine="openpyxl", dtype=str)

    # Normaliza nombres de columnas: quita espacios, minúsculas
    df.columns = df.columns.astype(str).str.strip().str.lower()

    # Limpia strings: trim y convierte vacíos a None
    for col in df.columns:
        df[col] = df[col].astype(str).str.strip()
        df[col] = df[col].replace({"": None, "nan": None, "NaN": None, "None": None})

    # Parse de columnas *_at si vienen (pero OJO: tú NO las insertas)
    for col in df.columns:
        if col.endswith("_at") and df[col].notna().any():
            parsed = pd.to_datetime(df[col], errors="coerce")
            df[col] = parsed.where(parsed.notna(), None)

    return df


def drop_identity_cols(df: pd.DataFrame, identity_cols: list[str]) -> pd.DataFrame:
    identity_cols = [c.strip().lower() for c in identity_cols]
    cols_present = [c for c in identity_cols if c in df.columns]
    return df.drop(columns=cols_present, errors="ignore")


def existing_ids(engine: Engine, table: str, id_col: str) -> set[int]:
    with engine.connect() as conn:
        rows = conn.execute(text(f"SELECT {id_col} FROM {table}")).fetchall()
    return {int(r[0]) for r in rows if r[0] is not None}
