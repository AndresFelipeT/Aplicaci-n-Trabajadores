"""Esquema SQLite y conexión. Equivale a las tablas/hojas del libro Excel."""
import sqlite3
from pathlib import Path

HORAS_MES = 210  # Valor Hora = Salario / 210 (columna E de DatosEmpleado)
PCT_SALUD = 0.04       # aporte del trabajador, sobre lo devengado (horas + extras)
PCT_PENSIONES = 0.04

# Hoja "Datos Recargo": (tipo, % recargo). El "Recargo Numerico" del Excel = 1 + %.
RECARGOS_INICIALES = [
    ("Recargo Nocturno en Jornada Ordinaria", 0.35),
    ("Hora extra diurna", 0.25),
    ("Hora extra nocturna", 0.75),
    ("Hora dominical o festiva ordinaria", 0.90),
    ("Hora nocturna dominical o Festiva", 1.25),
    ("Hora extra diurna dominical o festiva", 1.15),
    ("Hora extra nocturna dominical o festiva", 1.65),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS empleado (
    id       INTEGER PRIMARY KEY,
    cedula   TEXT UNIQUE,
    nombre   TEXT NOT NULL UNIQUE COLLATE NOCASE,
    salario  REAL NOT NULL DEFAULT 0 CHECK (salario >= 0),
    cargo    TEXT NOT NULL DEFAULT '',
    activo   INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS recargo (
    id          INTEGER PRIMARY KEY,
    nombre      TEXT NOT NULL UNIQUE,
    porcentaje  REAL NOT NULL CHECK (porcentaje >= 0)
);

-- Cada cierre mensual reemplaza "copiar la hoja Pagos a una hoja nueva".
CREATE TABLE IF NOT EXISTS cierre (
    id      INTEGER PRIMARY KEY,
    nombre  TEXT NOT NULL UNIQUE COLLATE NOCASE,
    fecha   TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- cierre_id NULL = pago del mes abierto (la tabla "Pagos" de la hoja).
-- valor_hora, factor_recargo y los % de salud/pensiones se congelan al registrar el pago.
CREATE TABLE IF NOT EXISTS pago (
    id               INTEGER PRIMARY KEY,
    fecha            TEXT NOT NULL,
    empleado_id      INTEGER NOT NULL REFERENCES empleado(id),
    valor_hora       REAL NOT NULL,
    horas            REAL NOT NULL DEFAULT 0 CHECK (horas >= 0),
    horas_extras     REAL NOT NULL DEFAULT 0 CHECK (horas_extras >= 0),
    recargo_id       INTEGER REFERENCES recargo(id),
    factor_recargo   REAL NOT NULL DEFAULT 0,
    bonificaciones   REAL NOT NULL DEFAULT 0,
    auxilio_transporte REAL NOT NULL DEFAULT 0,
    deducciones      REAL NOT NULL DEFAULT 0,
    cierre_id        INTEGER REFERENCES cierre(id),
    pct_salud        REAL NOT NULL DEFAULT 0.04,
    pct_pensiones    REAL NOT NULL DEFAULT 0.04
);

-- Colillas de pago emitidas. id = número consecutivo (AUTOINCREMENT: nunca se reutiliza).
-- Guarda una copia de los valores impresos.
CREATE TABLE IF NOT EXISTS colilla (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    empleado_id        INTEGER NOT NULL REFERENCES empleado(id),
    fecha_emision      TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    periodo_desde      TEXT NOT NULL,
    periodo_hasta      TEXT NOT NULL,
    salario            REAL NOT NULL,
    pago_mensual       REAL NOT NULL,
    auxilio_transporte REAL NOT NULL,
    bonificaciones     REAL NOT NULL,
    salud              REAL NOT NULL,
    pensiones          REAL NOT NULL,
    deducciones        REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS producto (
    id            INTEGER PRIMARY KEY,
    codigo        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    nombre        TEXT NOT NULL,
    saldo_inicial REAL NOT NULL DEFAULT 0,   -- hoja Productos (Saldo)
    costo         REAL NOT NULL DEFAULT 0 CHECK (costo >= 0)  -- hoja Costos
);

CREATE TABLE IF NOT EXISTS movimiento (   -- hoja Registro
    id             INTEGER PRIMARY KEY,
    fecha          TEXT NOT NULL,
    hora           TEXT NOT NULL DEFAULT '',  -- HH:MM ('' en movimientos anteriores a este campo)
    producto_id    INTEGER NOT NULL REFERENCES producto(id),
    entrada        REAL NOT NULL DEFAULT 0 CHECK (entrada >= 0),
    salida         REAL NOT NULL DEFAULT 0 CHECK (salida >= 0),
    observaciones  TEXT NOT NULL DEFAULT ''
);
"""

# Las vistas se recrean en cada arranque (después de migrar), así una base vieja
# recibe siempre la definición actual de los cálculos.
VISTAS = """
DROP VIEW IF EXISTS v_pago;
DROP VIEW IF EXISTS v_resumen;

-- devengado = horas + extras con recargo; base de salud y pensiones.
-- Salud y pensiones se restan del pago del día.
CREATE VIEW v_pago AS
SELECT y.*,
       y.devengado + y.bonificaciones + y.auxilio_transporte - y.deducciones
     - y.salud - y.pensiones AS pago_dia
FROM (
SELECT x.*,
       x.devengado * x.pct_salud     AS salud,
       x.devengado * x.pct_pensiones AS pensiones
FROM (
    SELECT p.*, e.nombre AS trabajador, e.cedula, r.nombre AS tipo_recargo,
           p.valor_hora * p.horas + p.factor_recargo * p.valor_hora * p.horas_extras AS devengado
    FROM pago p
    JOIN empleado e ON e.id = p.empleado_id
    LEFT JOIN recargo r ON r.id = p.recargo_id
) x
) y;

-- Hoja Resumen (tResumen)
CREATE VIEW v_resumen AS
SELECT id, codigo, producto, entradas, salidas, disponible, costo_unitario,
       disponible * costo_unitario AS valor_inventario
FROM (
    SELECT pr.id, pr.codigo, pr.nombre AS producto,
           COALESCE(SUM(m.entrada), 0) AS entradas,
           COALESCE(SUM(m.salida), 0)  AS salidas,
           pr.saldo_inicial + COALESCE(SUM(m.entrada), 0) - COALESCE(SUM(m.salida), 0) AS disponible,
           pr.costo AS costo_unitario
    FROM producto pr LEFT JOIN movimiento m ON m.producto_id = pr.id
    GROUP BY pr.id
);
"""


def _migrar(conn):
    """Agrega columnas nuevas a bases creadas con versiones anteriores."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(movimiento)")}
    if "hora" not in cols:
        conn.execute("ALTER TABLE movimiento ADD COLUMN hora TEXT NOT NULL DEFAULT ''")
    # Salud/pensiones (se restan del pago): los pagos abiertos quedan con el 4%; los de meses
    # ya cerrados con 0%, para que sus totales no cambien.
    cols = {r[1] for r in conn.execute("PRAGMA table_info(pago)")}
    for col in ("pct_salud", "pct_pensiones"):
        if col not in cols:
            conn.execute(f"ALTER TABLE pago ADD COLUMN {col} REAL NOT NULL DEFAULT 0.04")
            conn.execute(f"UPDATE pago SET {col} = 0 WHERE cierre_id IS NOT NULL")


def conectar(ruta: str | Path = "datos.db") -> sqlite3.Connection:
    """Abre (y crea si hace falta) la base. Use ':memory:' en pruebas."""
    conn = sqlite3.connect(str(ruta))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    _migrar(conn)
    conn.executescript(VISTAS)
    if conn.execute("SELECT COUNT(*) FROM recargo").fetchone()[0] == 0:
        conn.executemany("INSERT INTO recargo(nombre, porcentaje) VALUES (?, ?)", RECARGOS_INICIALES)
    conn.commit()
    return conn
