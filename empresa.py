# empresa.py
import pandas as pd
from sqlalchemy import text
from comloader import get_engine, read_excel_clean, drop_identity_cols


def upsert_empresa(df: pd.DataFrame):
    engine = get_engine()

    # Normaliza columnas esperadas (por si el Excel viene distinto)
    # Ya lo hace read_excel_clean, pero lo dejo por seguridad
    df.columns = df.columns.astype(str).str.strip().str.lower()

    # No mandes IDs ni created_at (los maneja la DB)
    df = drop_identity_cols(df, ["empresa_id", "created_at"])

    # Asegura columnas mínimas
    required = ["nombre", "ruc"]
    for c in required:
        if c not in df.columns:
            raise ValueError(f"Falta la columna obligatoria '{c}' en el Excel.")

    # Limpieza fina de ruc (quita .0 si viniera)
    df["ruc"] = df["ruc"].astype(str).str.strip()
    df["ruc"] = df["ruc"].str.replace(r"\.0$", "", regex=True)

    # Elimina filas sin ruc
    df = df[df["ruc"].notna()]

    # Validación: ruc longitud 13 (si quieres estricto)
    bad = df[~df["ruc"].str.fullmatch(r"\d{13}")]
    if not bad.empty:
        raise ValueError(
            "Hay RUC inválidos (deben ser 13 dígitos). Ejemplos:\n"
            + "\n".join(bad["ruc"].head(10).tolist())
        )

    # Asegura que existan columnas opcionales aunque el Excel no las traiga
    for opt in ["direccion", "telefono", "email"]:
        if opt not in df.columns:
            df[opt] = None

    sql = text("""
        INSERT INTO public.empresa (nombre, ruc, direccion, telefono, email)
        VALUES (:nombre, :ruc, :direccion, :telefono, :email)
        ON CONFLICT (ruc) DO UPDATE SET
            nombre    = EXCLUDED.nombre,
            direccion = EXCLUDED.direccion,
            telefono  = EXCLUDED.telefono,
            email     = EXCLUDED.email
    """)

    payload = df[["nombre", "ruc", "direccion", "telefono", "email"]].to_dict(orient="records")

    # Ejecuta en lote (más rápido que for)
    with engine.begin() as conn:
        conn.execute(sql, payload)

    print(f"[OK] Empresas procesadas: {len(payload)}")


if __name__ == "__main__":
    path = "empresa.xlsx"
    df = read_excel_clean(path)
    upsert_empresa(df)
