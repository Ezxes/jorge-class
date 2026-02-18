# load_cliente.py
import pandas as pd
from sqlalchemy import text
from comloader import get_engine, read_excel_clean, drop_identity_cols

def upsert_cliente(df: pd.DataFrame):
    engine = get_engine()

    df = drop_identity_cols(df, ["cliente_id", "created_at"])

    if "cedula" not in df.columns:
        raise ValueError("El Excel de cliente debe tener la columna 'cedula' para UPSERT.")
    if df["cedula"].isnull().any():
        raise ValueError("Hay filas con 'cedula' vacía. Completa la cédula o elimínalas.")

    sql = text("""
        INSERT INTO cliente (nombres, apellidos, cedula, telefono, email, direccion)
        VALUES (:nombres, :apellidos, :cedula, :telefono, :email, :direccion)
        ON CONFLICT (cedula) DO UPDATE SET
            nombres   = EXCLUDED.nombres,
            apellidos = EXCLUDED.apellidos,
            telefono  = EXCLUDED.telefono,
            email     = EXCLUDED.email,
            direccion = EXCLUDED.direccion
    """)

    payload = df.to_dict(orient="records")

    with engine.begin() as conn:
        for row in payload:
            conn.execute(sql, row)

    print(f"[OK] Clientes procesados: {len(payload)}")

if __name__ == "__main__":
    path = "cliente.xlsx"
    df = read_excel_clean(path)
    upsert_cliente(df)
