# producto.py
import pandas as pd
from sqlalchemy import text
from comloader import get_engine, read_excel_clean, drop_identity_cols

def to_bool(x):
    if x is None:
        return None
    s = str(x).strip().lower()
    return s in ("true", "1", "si", "sí", "verdadero", "v", "yes")

def upsert_producto(df: pd.DataFrame):
    engine = get_engine()
    df = drop_identity_cols(df, ["producto_id", "created_at"])

    required = ["empresa_id", "nombre", "precio", "stock", "activo"]
    for c in required:
        if c not in df.columns:
            raise ValueError(f"Falta columna obligatoria en producto.xlsx: '{c}'")

    # --- NORMALIZA TIPOS ---
    df["empresa_id"] = (
        df["empresa_id"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    )
    df["empresa_id"] = pd.to_numeric(df["empresa_id"], errors="coerce").astype("Int64")

    if df["empresa_id"].isna().any():
        bad_rows = df[df["empresa_id"].isna()]
        raise ValueError(
            "Hay filas con empresa_id inválido (no numérico). Ejemplos:\n"
            + bad_rows[["empresa_id", "nombre"]].head(10).to_string(index=False)
        )

    # precio con coma -> punto
    df["precio"] = (
        df["precio"].astype(str).str.strip().str.replace(",", ".", regex=False)
    )
    df["precio"] = pd.to_numeric(df["precio"], errors="coerce")

    if df["precio"].isna().any():
        bad_rows = df[df["precio"].isna()]
        raise ValueError(
            "Hay filas con precio inválido. Ejemplos:\n"
            + bad_rows[["nombre", "precio"]].head(10).to_string(index=False)
        )

    df["stock"] = pd.to_numeric(df["stock"], errors="coerce").astype("Int64")
    df["activo"] = df["activo"].apply(to_bool)

    if "descripcion" not in df.columns:
        df["descripcion"] = None

    # --- VALIDAR FK ---
    with engine.connect() as conn:
        valid_empresas = {
            int(row[0]) for row in conn.execute(text("SELECT empresa_id FROM empresa")).fetchall()
            if row[0] is not None
        }

    bad = df[~df["empresa_id"].isin(valid_empresas)]
    if not bad.empty:
        raise ValueError(
            "Hay productos con empresa_id que NO existe en 'empresa': "
            + ", ".join(str(int(x)) for x in sorted(set(bad["empresa_id"].dropna().tolist())))
        )

    # --- UPSERT ---
    sql = text("""
        INSERT INTO producto (empresa_id, nombre, descripcion, precio, stock, activo)
        VALUES (:empresa_id, :nombre, :descripcion, :precio, :stock, :activo)
        ON CONFLICT (empresa_id, nombre) DO UPDATE SET
            descripcion = EXCLUDED.descripcion,
            precio      = EXCLUDED.precio,
            stock       = EXCLUDED.stock,
            activo      = EXCLUDED.activo
    """)

    payload = df[["empresa_id","nombre","descripcion","precio","stock","activo"]].to_dict(orient="records")

    with engine.begin() as conn:
        conn.execute(sql, payload)

    print(f"[OK] Productos procesados: {len(payload)}")

if __name__ == "__main__":
    df = read_excel_clean("producto.xlsx")
    upsert_producto(df)
