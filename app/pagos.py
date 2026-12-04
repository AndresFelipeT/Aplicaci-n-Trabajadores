"""Módulo de pagos: empleados, recargos, pagos diarios, resumen mensual y cierre."""
import re
import sqlite3
from datetime import date

from .db import HORAS_MES, PCT_PENSIONES, PCT_SALUD

_INVALIDOS_HOJA = re.compile(r"[\\/?*\[\]:]")  # mismos caracteres que NombreHojaValido (VBA)


def valor_hora(salario: float) -> float:
    return salario / HORAS_MES


def calcular_devengado(vh, horas, horas_extras, factor_recargo):
    """Horas + extras con recargo (sin bonificaciones, auxilio ni deducciones)."""
    return vh * horas + factor_recargo * vh * horas_extras


def calcular_salud_pensiones(vh, horas, horas_extras, factor_recargo):
    """(salud, pensiones): 4% cada uno de lo devengado. Igual que v_pago (hay test)."""
    dev = calcular_devengado(vh, horas, horas_extras, factor_recargo)
    return dev * PCT_SALUD, dev * PCT_PENSIONES


# ---------- Empleados ----------
def listar_empleados(conn, solo_activos=True):
    sql = "SELECT *, salario / ? AS valor_hora FROM empleado"
    if solo_activos:
        sql += " WHERE activo = 1"
    return conn.execute(sql + " ORDER BY nombre", (HORAS_MES,)).fetchall()


def guardar_empleado(conn, nombre, salario, cargo="", cedula=None, id=None):
    nombre = (nombre or "").strip()
    if not nombre:
        raise ValueError("El nombre del trabajador es obligatorio.")
    if salario < 0:
        raise ValueError("El salario no puede ser negativo.")
    cedula = (cedula or "").strip() or None
    if id is None:
        # Si coincide con un trabajador desactivado (mismo nombre o cédula), se reactiva
        # ese registro en vez de crear otro, así conserva su historial de pagos.
        previo = conn.execute(
            "SELECT id FROM empleado WHERE activo = 0 AND (nombre = ? OR (? IS NOT NULL AND cedula = ?))"
            " ORDER BY nombre = ? DESC LIMIT 1", (nombre, cedula, cedula, nombre)).fetchone()
        if previo:
            id = previo["id"]
    try:
        if id is None:
            cur = conn.execute(
                "INSERT INTO empleado(cedula, nombre, salario, cargo) VALUES (?,?,?,?)",
                (cedula, nombre, salario, cargo.strip()))
            id = cur.lastrowid
        else:
            conn.execute(
                "UPDATE empleado SET cedula=?, nombre=?, salario=?, cargo=?, activo=1 WHERE id=?",
                (cedula, nombre, salario, cargo.strip(), id))
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        raise ValueError("Ya existe un trabajador con ese nombre o cédula.") from e
    return id


def eliminar_empleado(conn, id):
    """Borra si no tiene pagos; si los tiene, lo desactiva para conservar el historial."""
    tiene = conn.execute("SELECT 1 FROM pago WHERE empleado_id=? LIMIT 1", (id,)).fetchone()
    if tiene:
        conn.execute("UPDATE empleado SET activo=0 WHERE id=?", (id,))
    else:
        conn.execute("DELETE FROM empleado WHERE id=?", (id,))
    conn.commit()


# ---------- Recargos ----------
def listar_recargos(conn):
    return conn.execute(
        "SELECT id, nombre, porcentaje, 1 + porcentaje AS numerico FROM recargo ORDER BY id").fetchall()


def guardar_recargo(conn, nombre, porcentaje, id=None):
    nombre = (nombre or "").strip()
    if not nombre:
        raise ValueError("El nombre del recargo es obligatorio.")
    if porcentaje < 0:
        raise ValueError("El porcentaje de recargo no puede ser negativo.")
    try:
        if id is None:
            id = conn.execute("INSERT INTO recargo(nombre, porcentaje) VALUES (?,?)",
                              (nombre, porcentaje)).lastrowid
        else:
            conn.execute("UPDATE recargo SET nombre=?, porcentaje=? WHERE id=?", (nombre, porcentaje, id))
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        raise ValueError("Ya existe un recargo con ese nombre.") from e
    return id


# ---------- Pagos diarios ----------
def _fecha_iso(f):
    if isinstance(f, date):
        return f.isoformat()
    return date.fromisoformat(str(f)).isoformat()  # ValueError si es inválida


def _tarifas(conn, empleado_id, recargo_id):
    """(valor_hora, factor_recargo) vigentes del trabajador activo y el recargo elegido."""
    emp = conn.execute("SELECT salario FROM empleado WHERE id=? AND activo=1", (empleado_id,)).fetchone()
    if emp is None:
        raise ValueError("Trabajador no encontrado.")
    factor = 0.0
    if recargo_id is not None:
        r = conn.execute("SELECT porcentaje FROM recargo WHERE id=?", (recargo_id,)).fetchone()
        if r is None:
            raise ValueError("Tipo de recargo no encontrado.")
        factor = 1 + r["porcentaje"]
    return valor_hora(emp["salario"]), factor


def vista_previa_salud_pensiones(conn, empleado_id, horas, horas_extras=0, recargo_id=None):
    """Para el formulario de pago, antes de guardar."""
    vh, factor = _tarifas(conn, empleado_id, recargo_id)
    return calcular_salud_pensiones(vh, horas, horas_extras, factor)


def registrar_pago(conn, fecha, empleado_id, horas, horas_extras=0, recargo_id=None,
                   bonificaciones=0, auxilio_transporte=0, deducciones=0):
    valores = {"Horas": horas, "Horas extras": horas_extras, "Bonificaciones": bonificaciones,
               "Auxilio de transporte": auxilio_transporte, "Deducciones": deducciones}
    for campo, v in valores.items():
        if v < 0:
            raise ValueError(f"{campo} no puede ser negativo.")
    vh, factor = _tarifas(conn, empleado_id, recargo_id)
    cur = conn.execute(
        """INSERT INTO pago(fecha, empleado_id, valor_hora, horas, horas_extras, recargo_id,
                            factor_recargo, bonificaciones, auxilio_transporte, deducciones,
                            pct_salud, pct_pensiones)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (_fecha_iso(fecha), empleado_id, vh, horas, horas_extras, recargo_id, factor,
         bonificaciones, auxilio_transporte, deducciones, PCT_SALUD, PCT_PENSIONES))
    conn.commit()
    return cur.lastrowid


def eliminar_pago(conn, id):
    cur = conn.execute("DELETE FROM pago WHERE id=? AND cierre_id IS NULL", (id,))
    conn.commit()
    if cur.rowcount == 0:
        raise ValueError("Solo se pueden eliminar pagos del mes abierto.")


def listar_pagos(conn, empleado_id=None, cierre_id=None):
    """cierre_id=None -> mes abierto. empleado_id filtra (equivale al filtro G3 del Excel)."""
    sql = "SELECT * FROM v_pago WHERE cierre_id IS ?"
    args = [cierre_id]
    if empleado_id is not None:
        sql += " AND empleado_id = ?"
        args.append(empleado_id)
    return conn.execute(sql + " ORDER BY fecha, id", args).fetchall()


def pago_mensual(conn, cierre_id=None):
    """Tabla PagoMensual: un renglón por trabajador activo (o con pagos en el periodo)."""
    return conn.execute(
        """SELECT e.id, e.id AS empleado_id, e.nombre AS trabajador,
                  COALESCE(SUM(v.pago_dia), 0) AS pago_mes,
                  COALESCE(SUM(v.salud), 0) AS salud,
                  COALESCE(SUM(v.pensiones), 0) AS pensiones
           FROM empleado e
           LEFT JOIN v_pago v ON v.empleado_id = e.id AND v.cierre_id IS ?
           WHERE e.activo = 1 OR v.id IS NOT NULL
           GROUP BY e.id ORDER BY e.nombre""", (cierre_id,)).fetchall()


# ---------- Colilla de pago ----------
def datos_colilla(conn, empleado_id, hoy=None) -> dict:
    """Valores de la colilla del trabajador con los pagos del mes abierto.
    Periodo: del día 1 del mes de 'hoy' hasta 'hoy'. Montos redondeados al peso,
    así los totales impresos cuadran con las filas."""
    hoy = hoy or date.today()
    emp = conn.execute("SELECT * FROM empleado WHERE id=?", (empleado_id,)).fetchone()
    if emp is None:
        raise ValueError("Trabajador no encontrado.")
    s = conn.execute(
        """SELECT COUNT(*) AS n,
                  COALESCE(SUM(devengado), 0) AS pago_mensual,
                  COALESCE(SUM(auxilio_transporte), 0) AS auxilio_transporte,
                  COALESCE(SUM(bonificaciones), 0) AS bonificaciones,
                  COALESCE(SUM(salud), 0) AS salud,
                  COALESCE(SUM(pensiones), 0) AS pensiones,
                  COALESCE(SUM(deducciones), 0) AS deducciones
           FROM v_pago WHERE empleado_id = ? AND cierre_id IS NULL""", (empleado_id,)).fetchone()
    if s["n"] == 0:
        raise ValueError(f"{emp['nombre']} no tiene pagos en el mes abierto.")
    d = {k: round(s[k]) for k in ("pago_mensual", "auxilio_transporte", "bonificaciones",
                                   "salud", "pensiones", "deducciones")}
    d["total_ingresos"] = d["pago_mensual"] + d["auxilio_transporte"] + d["bonificaciones"]
    d["total_descuentos"] = d["salud"] + d["pensiones"] + d["deducciones"]
    d["total"] = d["total_ingresos"] - d["total_descuentos"]
    d.update(empleado_id=emp["id"], nombre=emp["nombre"], cedula=emp["cedula"] or "",
             cargo=emp["cargo"], salario=emp["salario"],
             periodo_desde=hoy.replace(day=1).isoformat(), periodo_hasta=hoy.isoformat())
    return d


def emitir_colilla(conn, empleado_id, escribir, hoy=None) -> dict:
    """Asigna el siguiente número consecutivo y llama escribir(datos) (p. ej. genera el PDF).
    El número solo queda guardado si escribir() termina sin error."""
    d = datos_colilla(conn, empleado_id, hoy)
    try:
        d["numero"] = conn.execute(
            """INSERT INTO colilla(empleado_id, periodo_desde, periodo_hasta, salario, pago_mensual,
                                   auxilio_transporte, bonificaciones, salud, pensiones, deducciones)
               VALUES (:empleado_id, :periodo_desde, :periodo_hasta, :salario, :pago_mensual,
                       :auxilio_transporte, :bonificaciones, :salud, :pensiones, :deducciones)""",
            d).lastrowid
        escribir(d)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return d


# ---------- Cierre mensual ----------
def nombre_cierre_valido(txt: str) -> str:
    return _INVALIDOS_HOJA.sub("-", (txt or "").strip())[:31]


def cerrar_mes(conn, nombre) -> int:
    """Equivale a CerrarPagos: congela los pagos abiertos bajo un nombre y reinicia el mes."""
    nombre = nombre_cierre_valido(nombre)
    if not nombre:
        raise ValueError("Escribe el nombre del mes a cerrar.")
    if conn.execute("SELECT 1 FROM cierre WHERE nombre=?", (nombre,)).fetchone():
        raise ValueError(f"Ya existe un cierre llamado '{nombre}'.")
    if not conn.execute("SELECT 1 FROM pago WHERE cierre_id IS NULL LIMIT 1").fetchone():
        raise ValueError("No hay pagos abiertos para cerrar.")
    try:
        cid = conn.execute("INSERT INTO cierre(nombre) VALUES (?)", (nombre,)).lastrowid
        conn.execute("UPDATE pago SET cierre_id=? WHERE cierre_id IS NULL", (cid,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return cid


def listar_cierres(conn):
    return conn.execute("SELECT * FROM cierre ORDER BY id DESC").fetchall()
