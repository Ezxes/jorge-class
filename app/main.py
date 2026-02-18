from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.responses import RedirectResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from app.db import engine
from fastapi.staticfiles import StaticFiles
from datetime import datetime
from fastapi import HTTPException


app = FastAPI()

app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    with engine.connect() as conn:
        # --- KPIs ---
        ventas = conn.execute(
            text("SELECT COUNT(*) FROM venta WHERE deleted_at IS NULL")
        ).scalar() or 0

        clientes = conn.execute(
            text("SELECT COUNT(*) FROM cliente WHERE deleted_at IS NULL")
        ).scalar() or 0

        productos = conn.execute(
            text("SELECT COUNT(*) FROM producto WHERE deleted_at IS NULL")
        ).scalar() or 0

        # --- Últimas ventas (tabla) ---
        ventas_recientes = conn.execute(text("""
            SELECT v.venta_id,
                   c.nombres AS cliente_nombre,
                   v.fecha,
                   v.total
            FROM venta v
            JOIN cliente c ON c.cliente_id = v.cliente_id
            WHERE v.deleted_at IS NULL
            ORDER BY v.fecha DESC
            LIMIT 8
        """)).mappings().all()

        # Formateo simple para que se vea bonito en HTML
        ventas_recientes_fmt = []
        for v in ventas_recientes:
            fecha_dt = v["fecha"]
            fecha_str = fecha_dt.strftime("%Y-%m-%d %H:%M") if fecha_dt else ""
            total_str = f"{float(v['total'] or 0):.2f}"
            ventas_recientes_fmt.append({
                "venta_id": v["venta_id"],
                "cliente_nombre": v["cliente_nombre"],
                "fecha": fecha_str,
                "total": total_str,
            })

        # --- Gráfica 1: Ventas por día (últimos 14 días) ---
        # Nota: usamos DATE(v.fecha) para agrupar por día.
        ventas_por_dia = conn.execute(text("""
            SELECT DATE(v.fecha) AS dia,
                   COALESCE(SUM(v.total), 0) AS total_dia
            FROM venta v
            WHERE v.deleted_at IS NULL
              AND v.fecha >= (NOW() - INTERVAL '14 days')
            GROUP BY DATE(v.fecha)
            ORDER BY dia ASC
        """)).mappings().all()

        ventas_labels = [str(r["dia"]) for r in ventas_por_dia]
        ventas_data = [float(r["total_dia"] or 0) for r in ventas_por_dia]

        # --- Gráfica 2: Top productos (por cantidad vendida) ---
        top_productos = conn.execute(text("""
            SELECT p.nombre AS producto,
                   COALESCE(SUM(d.cantidad), 0) AS cantidad_total
            FROM venta_detalle d
            JOIN venta v ON v.venta_id = d.venta_id
            JOIN producto p ON p.producto_id = d.producto_id
            WHERE v.deleted_at IS NULL
            GROUP BY p.nombre
            ORDER BY cantidad_total DESC
            LIMIT 5
        """)).mappings().all()

        top_labels = [r["producto"] for r in top_productos]
        top_data = [int(r["cantidad_total"] or 0) for r in top_productos]

    return templates.TemplateResponse(
        "home.html",
        {
            "request": request,
            "active": "dashboard",  
            "resumen": {
                "ventas": ventas,
                "clientes": clientes,
                "productos": productos
            },
            "ventas_recientes": ventas_recientes_fmt,
            "ventas_labels": ventas_labels,
            "ventas_data": ventas_data,
            "top_labels": top_labels,
            "top_data": top_data,
        }
    )



@app.get("/ventas", response_class=HTMLResponse)
def ventas_list(request: Request):
    with engine.connect() as conn:
        ventas = conn.execute(text("""
    SELECT v.venta_id, v.fecha, v.total, c.nombres AS cliente
    FROM venta v
    JOIN cliente c ON c.cliente_id = v.cliente_id
    WHERE v.deleted_at IS NULL
    ORDER BY v.venta_id DESC
""")).mappings().all()


    return templates.TemplateResponse(
        "ventas_list.html",
        {"request": request, "ventas": ventas}
    )


@app.get("/ventas/nueva", response_class=HTMLResponse)
def ventas_new(request: Request):
    with engine.connect() as conn:
        clientes = conn.execute(
            text("SELECT cliente_id, nombres FROM cliente ORDER BY nombres")
        ).mappings().all()

        productos = conn.execute(
            text("SELECT producto_id, nombre, precio, stock FROM producto ORDER BY nombre")
        ).mappings().all()

    return templates.TemplateResponse(
        "ventas_new.html",
        {"request": request, "clientes": clientes, "productos": productos}
    )


@app.post("/ventas/nueva")
def crear_venta(
    cliente_id: int = Form(...),
    producto_id: int = Form(...),
    cantidad: int = Form(...)
):
    with engine.begin() as conn:
        precio = conn.execute(
            text("SELECT precio FROM producto WHERE producto_id=:pid"),
            {"pid": producto_id}
        ).scalar_one()

        venta_id = conn.execute(
            text("INSERT INTO venta (cliente_id) VALUES (:cid) RETURNING venta_id"),
            {"cid": cliente_id}
        ).scalar_one()

        conn.execute(text("""
            INSERT INTO venta_detalle (venta_id, producto_id, cantidad, precio_unit)
            VALUES (:vid, :pid, :cant, :p)
        """), {
            "vid": venta_id,
            "pid": producto_id,
            "cant": cantidad,
            "p": precio
        })

        total = conn.execute(text("""
            SELECT SUM(subtotal)
            FROM venta_detalle
            WHERE venta_id=:vid
        """), {"vid": venta_id}).scalar_one()

        conn.execute(
            text("UPDATE venta SET total=:t WHERE venta_id=:vid"),
            {"t": total, "vid": venta_id}
        )

    return RedirectResponse("/ventas", status_code=303)

@app.get("/ventas/{venta_id}", response_class=HTMLResponse)
def venta_detalle(request: Request, venta_id: int):
    with engine.connect() as conn:
        venta = conn.execute(text("""
            SELECT v.venta_id, v.fecha, v.total, c.nombres AS cliente
            FROM venta v
            JOIN cliente c ON c.cliente_id = v.cliente_id
            WHERE v.venta_id = :vid
        """), {"vid": venta_id}).mappings().first()

        if not venta:
            raise HTTPException(status_code=404, detail="Venta no encontrada")

        detalles = conn.execute(text("""
            SELECT d.producto_id, p.nombre, d.cantidad, d.precio_unit,
                   (d.cantidad * d.precio_unit) AS subtotal
            FROM venta_detalle d
            JOIN producto p ON p.producto_id = d.producto_id
            WHERE d.venta_id = :vid
        """), {"vid": venta_id}).mappings().all()

    return templates.TemplateResponse(
        "venta_detail.html",
        {"request": request, "venta": venta, "detalles": detalles}
    )


@app.get("/ventas/{venta_id}/editar", response_class=HTMLResponse)
def venta_edit(request: Request, venta_id: int):
    with engine.connect() as conn:
        venta = conn.execute(text("""
            SELECT venta_id, cliente_id, fecha
            FROM venta
            WHERE venta_id = :vid
        """), {"vid": venta_id}).mappings().first()

        if not venta:
            raise HTTPException(status_code=404, detail="Venta no encontrada")

        clientes = conn.execute(
            text("SELECT cliente_id, nombres FROM cliente ORDER BY nombres")
        ).mappings().all()

    return templates.TemplateResponse(
        "venta_edit.html",
        {"request": request, "venta": venta, "clientes": clientes}
    )


@app.post("/ventas/{venta_id}/editar")
def venta_edit_post(
    venta_id: int,
    cliente_id: int = Form(...),
    fecha: str = Form(...)
):
    # fecha llega como texto: "2026-01-14T10:04" (input type datetime-local)
    fecha_dt = datetime.fromisoformat(fecha)

    with engine.begin() as conn:
        res = conn.execute(text("""
            UPDATE venta
            SET cliente_id = :cid,
                fecha = :f
            WHERE venta_id = :vid
        """), {"cid": cliente_id, "f": fecha_dt, "vid": venta_id})

        if res.rowcount == 0:
            raise HTTPException(status_code=404, detail="Venta no encontrada")

    return RedirectResponse(f"/ventas/{venta_id}", status_code=303)


@app.post("/ventas/{venta_id}/eliminar")
def eliminar_venta(venta_id: int):
    with engine.begin() as conn:
        conn.execute(text("""
            UPDATE venta
            SET deleted_at = NOW()
            WHERE venta_id = :vid
        """), {"vid": venta_id})

    return RedirectResponse("/ventas", status_code=303)

@app.get("/clientes", response_class=HTMLResponse)
def clientes_list(request: Request):
    with engine.connect() as conn:
        clientes = conn.execute(text("""
            SELECT cliente_id, nombres, apellidos, cedula, telefono, email, direccion
            FROM cliente
            WHERE deleted_at IS NULL
            ORDER BY cliente_id DESC
        """)).mappings().all()

    return templates.TemplateResponse(
        "clientes_list.html",
        {"request": request, "clientes": clientes}
    )
    
@app.get("/clientes/nuevo", response_class=HTMLResponse)
def clientes_new_form(request: Request):
    return templates.TemplateResponse(
        "clientes_new.html",
        {"request": request}
    )
    
@app.post("/clientes/nuevo")
def clientes_new(
    nombres: str = Form(...),
    apellidos: str = Form(...),
    cedula: str = Form(...),
    telefono: str = Form(None),
    email: str = Form(None),
    direccion: str = Form(None),
):
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO cliente (nombres, apellidos, cedula, telefono, email, direccion)
            VALUES (:nombres, :apellidos, :cedula, :telefono, :email, :direccion)
        """), {
            "nombres": nombres,
            "apellidos": apellidos,
            "cedula": cedula,
            "telefono": telefono,
            "email": email,
            "direccion": direccion
        })

    return RedirectResponse("/clientes", status_code=303)
    

@app.get("/clientes/{cliente_id}/editar", response_class=HTMLResponse)
def clientes_edit_form(request: Request, cliente_id: int):
    with engine.connect() as conn:
        cliente = conn.execute(text("""
            SELECT cliente_id, nombres, apellidos, cedula, telefono, email, direccion
            FROM cliente
            WHERE cliente_id = :id AND deleted_at IS NULL
        """), {"id": cliente_id}).mappings().first()

    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")

    return templates.TemplateResponse(
        "clientes_edit.html",
        {"request": request, "cliente": cliente}
    )

@app.post("/clientes/{cliente_id}/editar")
def clientes_edit(
    cliente_id: int,
    nombres: str = Form(...),
    apellidos: str = Form(...),
    cedula: str = Form(...),
    telefono: str = Form(None),
    email: str = Form(None),
    direccion: str = Form(None),
):
    with engine.begin() as conn:
        res = conn.execute(text("""
            UPDATE cliente
            SET nombres = :nombres,
                apellidos = :apellidos,
                cedula = :cedula,
                telefono = :telefono,
                email = :email,
                direccion = :direccion
            WHERE cliente_id = :id AND deleted_at IS NULL
        """), {
            "id": cliente_id,
            "nombres": nombres,
            "apellidos": apellidos,
            "cedula": cedula,
            "telefono": telefono,
            "email": email,
            "direccion": direccion
        })

    return RedirectResponse("/clientes", status_code=303)

@app.post("/clientes/{cliente_id}/eliminar")
def clientes_delete(cliente_id: int):
    with engine.begin() as conn:
        conn.execute(text("""
            UPDATE cliente
            SET deleted_at = NOW()
            WHERE cliente_id = :id AND deleted_at IS NULL
        """), {"id": cliente_id})

    return RedirectResponse("/clientes", status_code=303)

@app.get("/productos", response_class=HTMLResponse)
def productos_list(request: Request):
    with engine.connect() as conn:
        productos = conn.execute(text("""
            SELECT producto_id, nombre, precio
            FROM producto
            WHERE deleted_at IS NULL
            ORDER BY producto_id DESC
        """)).mappings().all()

    return templates.TemplateResponse(
        "productos_list.html",
        {"request": request, "productos": productos}
    )

@app.get("/productos/nuevo", response_class=HTMLResponse)
def productos_new_form(request: Request):
    with engine.connect() as conn:
        empresas = conn.execute(
            text("SELECT empresa_id, nombre FROM empresa ORDER BY nombre")
        ).mappings().all()

    return templates.TemplateResponse(
        "productos_new.html",
        {"request": request, "empresas": empresas}
    )


@app.post("/productos/nuevo")
def productos_new(
    empresa_id: int = Form(...),
    nombre: str = Form(...),
    descripcion: str = Form(None),
    precio: float = Form(...),
    stock: int = Form(...),
    activo: str = Form(...),  # "true"/"false"
):
    activo_bool = str(activo).strip().lower() in ("true", "1", "si", "sí", "yes")

    try:
        with engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO producto (empresa_id, nombre, descripcion, precio, stock, activo)
                VALUES (:empresa_id, :nombre, :descripcion, :precio, :stock, :activo)
            """), {
                "empresa_id": empresa_id,
                "nombre": nombre.strip(),
                "descripcion": (descripcion.strip() if descripcion else None),
                "precio": precio,
                "stock": stock,
                "activo": activo_bool
            })
    except Exception as e:
        # Si quieres, aquí puedes imprimir e para ver el error real.
        # Pero mejor: devolver 400 con mensaje entendible.
        raise HTTPException(status_code=400, detail=f"No se pudo guardar el producto: {e}")

    return RedirectResponse("/productos", status_code=303)

@app.get("/productos/{producto_id}/editar", response_class=HTMLResponse)
def productos_edit_form(request: Request, producto_id: int):
    with engine.connect() as conn:
        producto = conn.execute(text("""
            SELECT producto_id, nombre, precio
            FROM producto
            WHERE producto_id = :id AND deleted_at IS NULL
        """), {"id": producto_id}).mappings().first()

    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")

    return templates.TemplateResponse(
        "productos_edit.html",
        {"request": request, "producto": producto}
    )

@app.post("/productos/{producto_id}/editar")
def productos_edit(
    producto_id: int,
    nombre: str = Form(...),
    precio: float = Form(...),
):
    with engine.begin() as conn:
        conn.execute(text("""
            UPDATE producto
            SET nombre = :nombre,
                precio = :precio
            WHERE producto_id = :id AND deleted_at IS NULL
        """), {
            "id": producto_id,
            "nombre": nombre,
            "precio": precio
        })

    return RedirectResponse("/productos", status_code=303)

@app.post("/admin/reset/ventas")
def admin_reset_ventas():
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE venta_detalle, venta RESTART IDENTITY"))
    return RedirectResponse("/", status_code=303)
