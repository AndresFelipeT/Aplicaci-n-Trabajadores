"""Módulo de inventario: productos, movimientos, resumen y métricas del dashboard."""
import sqlite3
from datetime import date, datetime

# Momento de un movimiento como texto comparable 'YYYY-MM-DD HH:MM'.
# Movimientos antiguos sin hora cuentan como 00:00.
_MOMENTO = "(m.fecha || ' ' || COALESCE(NULLIF(m.hora, ''), '00:00'))"


def _limite(v, fin):
    """'YYYY-MM-DD' o 'YYYY-MM-DD HH:MM' (o date/datetime) -> 'YYYY-MM-DD HH:MM'.
    Una fecha sola abarca el día completo: 00:00 como inicio, 23:59 como fin."""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M")
    if isinstance(v, date):
        v = v.isoformat()
    v = str(v).strip()
    try:
        if len(v) == 10:
            return date.fromisoformat(v).isoformat() + (" 23:59" if fin else " 00:00")
        return datetime.strptime(v, "%Y-%m-%d %H:%M").strftime("%Y-%m-%d %H:%M")
    except ValueError as e:
        raise ValueError("Fecha inválida en el filtro (use AAAA-MM-DD HH:MM).") from e


def _filtros(texto, desde, hasta):
    """Normaliza los filtros: texto -> patrón LIKE, desde/hasta -> 'YYYY-MM-DD HH:MM' (None = sin límite)."""
    texto = (texto or "").strip()
    return (f"%{texto}%" if texto else None,
            _limite(desde, False) if desde else None,
            _limite(hasta, True) if hasta else None)


def guardar_producto(conn, codigo, nombre, saldo_inicial=0, costo=0, id=None):
    codigo = (codigo or "").strip()
    nombre = (nombre or "").strip()
    if not codigo or not nombre:
        raise ValueError("Código y producto son obligatorios.")
    if costo < 0:
        raise ValueError("El costo no puede ser negativo.")
    try:
        if id is None:
            id = conn.execute(
                "INSERT INTO producto(codigo, nombre, saldo_inicial, costo) VALUES (?,?,?,?)",
                (codigo, nombre, saldo_inicial, costo)).lastrowid
        else:
            conn.execute("UPDATE producto SET codigo=?, nombre=?, saldo_inicial=?, costo=? WHERE id=?",
                         (codigo, nombre, saldo_inicial, costo, id))
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        raise ValueError("Ya existe un producto con ese código.") from e
    return id


def listar_productos(conn):
    return conn.execute("SELECT * FROM producto ORDER BY codigo").fetchall()


def eliminar_producto(conn, id):
    if conn.execute("SELECT 1 FROM movimiento WHERE producto_id=? LIMIT 1", (id,)).fetchone():
        raise ValueError("El producto tiene movimientos; no se puede eliminar.")
    conn.execute("DELETE FROM producto WHERE id=?", (id,))
    conn.commit()


def registrar_movimiento(conn, codigo, entrada=0, salida=0, observaciones="", momento=None):
    """La fecha y la hora se toman del reloj del equipo. 'momento' (datetime) solo se usa en pruebas."""
    momento = momento or datetime.now()
    p = conn.execute("SELECT id FROM producto WHERE codigo=?", ((codigo or "").strip(),)).fetchone()
    if p is None:
        raise ValueError(f"No existe el producto con código '{codigo}'.")
    if entrada < 0 or salida < 0:
        raise ValueError("Entrada y salida no pueden ser negativas.")
    if entrada == 0 and salida == 0:
        raise ValueError("Indica una entrada o una salida.")
    cur = conn.execute(
        "INSERT INTO movimiento(fecha, hora, producto_id, entrada, salida, observaciones) VALUES (?,?,?,?,?,?)",
        (momento.strftime("%Y-%m-%d"), momento.strftime("%H:%M"), p["id"], entrada, salida,
         observaciones.strip()))
    conn.commit()
    return cur.lastrowid


def listar_movimientos(conn, texto=None, desde=None, hasta=None):
    """texto busca en código o nombre del producto; desde/hasta ('YYYY-MM-DD' o 'YYYY-MM-DD HH:MM') son inclusivos."""
    t, d, h = _filtros(texto, desde, hasta)
    return conn.execute(
        f"""SELECT m.id, m.fecha, m.hora, p.codigo, p.nombre AS producto, m.entrada, m.salida, m.observaciones
           FROM movimiento m JOIN producto p ON p.id = m.producto_id
           WHERE (:t IS NULL OR p.codigo LIKE :t OR p.nombre LIKE :t)
             AND (:d IS NULL OR {_MOMENTO} >= :d) AND (:h IS NULL OR {_MOMENTO} <= :h)
           ORDER BY m.fecha DESC, m.hora DESC, m.id DESC""", {"t": t, "d": d, "h": h}).fetchall()


def eliminar_movimiento(conn, id):
    conn.execute("DELETE FROM movimiento WHERE id=?", (id,))
    conn.commit()


def resumen(conn, texto=None, desde=None, hasta=None):
    """Como v_resumen, con filtros. Entradas/salidas cuentan solo lo del periodo;
    disponible y valor son el saldo al cierre de 'hasta'. Sin filtros coincide con v_resumen (hay test)."""
    t, d, h = _filtros(texto, desde, hasta)
    return conn.execute(
        f"""SELECT id, codigo, producto, entradas, salidas, disponible, costo_unitario,
                  disponible * costo_unitario AS valor_inventario
           FROM (
               SELECT pr.id, pr.codigo, pr.nombre AS producto,
                      COALESCE(SUM(CASE WHEN :d IS NULL OR {_MOMENTO} >= :d THEN m.entrada END), 0) AS entradas,
                      COALESCE(SUM(CASE WHEN :d IS NULL OR {_MOMENTO} >= :d THEN m.salida END), 0)  AS salidas,
                      pr.saldo_inicial + COALESCE(SUM(m.entrada), 0) - COALESCE(SUM(m.salida), 0) AS disponible,
                      pr.costo AS costo_unitario
               FROM producto pr
               LEFT JOIN movimiento m ON m.producto_id = pr.id AND (:h IS NULL OR {_MOMENTO} <= :h)
               WHERE :t IS NULL OR pr.codigo LIKE :t OR pr.nombre LIKE :t
               GROUP BY pr.id
           ) ORDER BY codigo""", {"t": t, "d": d, "h": h}).fetchall()


def referencias(conn) -> dict:
    """Hoja Referencias: métricas que alimentan el dashboard."""
    filas = conn.execute("SELECT producto, disponible, valor_inventario FROM v_resumen ORDER BY id").fetchall()
    n = len(filas)
    r = {
        "total_unidades": sum(f["disponible"] for f in filas),
        "valor_total": sum(f["valor_inventario"] for f in filas),
        "referencias_totales": n,
        "con_stock": sum(1 for f in filas if f["disponible"] > 0),
        "en_cero": sum(1 for f in filas if f["disponible"] == 0),
        "negativas": sum(1 for f in filas if f["disponible"] < 0),
        "producto_mas_stock": None, "producto_menos_stock": None,
        "stock_maximo": 0, "stock_minimo": 0,
    }
    for k in ("con_stock", "en_cero", "negativas"):
        r["pct_" + k] = (r[k] / n) if n else 0
    if filas:
        mx = max(filas, key=lambda f: f["disponible"])   # primer empate, como MATCH(...,0)
        mn = min(filas, key=lambda f: f["disponible"])
        r.update(producto_mas_stock=mx["producto"], stock_maximo=mx["disponible"],
                 producto_menos_stock=mn["producto"], stock_minimo=mn["disponible"])
    return r


def top_stock(conn, n=10):
    """Top-n por disponible (columnas AB/AC de la hoja Dashboard)."""
    return conn.execute(
        "SELECT producto, disponible FROM v_resumen ORDER BY disponible DESC, id ASC LIMIT ?", (n,)).fetchall()
