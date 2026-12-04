import unittest
from datetime import datetime

from app import inventario as inv, pagos
from app.db import conectar


class PagosTest(unittest.TestCase):
    def setUp(self):
        self.c = conectar(":memory:")
        self.ana = pagos.guardar_empleado(self.c, "Ana", 2_100_000, "Operaria", "123")
        self.luis = pagos.guardar_empleado(self.c, "Luis", 4_200_000, "Jefe", "456")

    def test_valor_hora_y_recargos_iniciales(self):
        self.assertAlmostEqual(pagos.listar_empleados(self.c)[0]["valor_hora"], 10_000)
        num = {r["nombre"]: r["numerico"] for r in pagos.listar_recargos(self.c)}
        self.assertEqual(len(num), 7)
        self.assertAlmostEqual(num["Hora extra nocturna dominical o festiva"], 2.65)
        self.assertAlmostEqual(num["Recargo Nocturno en Jornada Ordinaria"], 1.35)

    def test_pago_dia_formula_excel(self):
        rid = [r["id"] for r in pagos.listar_recargos(self.c) if r["nombre"] == "Hora extra diurna"][0]
        pid = pagos.registrar_pago(self.c, "2026-11-03", self.ana, 8, 2, rid, 5000, 2000, 1000)
        devengado = 10_000 * 8 + 1.25 * 10_000 * 2
        esperado = devengado * 0.92 + 5000 + 2000 - 1000      # menos 4% salud y 4% pensiones
        fila = pagos.listar_pagos(self.c)[0]
        self.assertAlmostEqual(fila["pago_dia"], esperado)
        self.assertEqual(fila["id"], pid)

    def test_salud_y_pensiones(self):
        rid = [r["id"] for r in pagos.listar_recargos(self.c) if r["nombre"] == "Hora extra diurna"][0]
        previa = pagos.vista_previa_salud_pensiones(self.c, self.ana, 8, 2, rid)
        pagos.registrar_pago(self.c, "2026-11-03", self.ana, 8, 2, rid, 5000, 2000, 1000)
        pagos.registrar_pago(self.c, "2026-11-04", self.ana, 4)
        f = pagos.listar_pagos(self.c)[0]
        base = 10_000 * 8 + 1.25 * 10_000 * 2                  # sin bonif., auxilio ni deducciones
        self.assertAlmostEqual(f["salud"], base * 0.04)
        self.assertAlmostEqual(f["pensiones"], base * 0.04)
        self.assertAlmostEqual(previa[0], f["salud"])            # vista previa = v_pago
        self.assertAlmostEqual(previa[1], f["pensiones"])
        self.assertAlmostEqual(f["pago_dia"], base * 0.92 + 5000 + 2000 - 1000)   # sí se restan
        m = {r["trabajador"]: r for r in pagos.pago_mensual(self.c)}
        self.assertAlmostEqual(m["Ana"]["salud"], (base + 40_000) * 0.04)
        self.assertAlmostEqual(m["Ana"]["pensiones"], (base + 40_000) * 0.04)
        self.assertEqual((m["Luis"]["salud"], m["Luis"]["pensiones"]), (0, 0))

    def test_migracion_salud_pensiones_en_pagos_viejos(self):
        import os, sqlite3, tempfile
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "vieja.db")
            c = conectar(ruta)
            pagos.guardar_empleado(c, "Ana", 2_100_000)
            pagos.registrar_pago(c, "2026-10-03", 1, 8)
            cid = pagos.cerrar_mes(c, "Octubre 2026")
            pagos.registrar_pago(c, "2026-11-03", 1, 8)                  # queda abierto
            c.close()
            # simula la base anterior: sin columnas de salud/pensiones y con la vista vieja
            v = sqlite3.connect(ruta)
            v.executescript("""DROP VIEW v_pago;
                ALTER TABLE pago DROP COLUMN pct_salud; ALTER TABLE pago DROP COLUMN pct_pensiones;
                CREATE VIEW v_pago AS SELECT p.*, 0 AS pago_dia FROM pago p;""")
            v.close()
            c = conectar(ruta)
            cerrado = pagos.listar_pagos(c, cierre_id=cid)[0]
            self.assertEqual((cerrado["salud"], cerrado["pensiones"]), (0, 0))   # mes cerrado no cambia
            self.assertAlmostEqual(cerrado["pago_dia"], 80_000)
            abierto = pagos.listar_pagos(c)[0]
            self.assertAlmostEqual(abierto["salud"], 80_000 * 0.04)             # mes abierto al 4%
            self.assertAlmostEqual(abierto["pago_dia"], 80_000 * 0.92)          # vista actualizada
            c.close()

    def test_colilla_valores_y_consecutivo(self):
        from datetime import date
        rid = [r["id"] for r in pagos.listar_recargos(self.c) if r["nombre"] == "Hora extra diurna"][0]
        pagos.registrar_pago(self.c, "2026-10-30", self.ana, 8)
        pagos.cerrar_mes(self.c, "Octubre")                                  # no entra en la colilla
        pagos.registrar_pago(self.c, "2026-11-03", self.ana, 8, 2, rid, 50_000, 162_000, 10_000)
        pagos.registrar_pago(self.c, "2026-11-04", self.ana, 8)
        hoy = date(2026, 11, 20)
        escritas = []
        d = pagos.emitir_colilla(self.c, self.ana, escritas.append, hoy=hoy)
        self.assertEqual(escritas, [d])
        self.assertEqual((d["numero"], d["periodo_desde"], d["periodo_hasta"]), (1, "2026-11-01", "2026-11-20"))
        self.assertEqual((d["nombre"], d["cedula"], d["cargo"], d["salario"]), ("Ana", "123", "Operaria", 2_100_000))
        self.assertEqual(d["pago_mensual"], 80_000 + 25_000 + 80_000)       # horas + extras con recargo
        self.assertEqual((d["auxilio_transporte"], d["bonificaciones"], d["deducciones"]), (162_000, 50_000, 10_000))
        self.assertEqual((d["salud"], d["pensiones"]), (7_400, 7_400))
        self.assertEqual(d["total_ingresos"], 185_000 + 162_000 + 50_000)
        self.assertEqual(d["total_descuentos"], 7_400 * 2 + 10_000)
        self.assertEqual(d["total"], d["total_ingresos"] - d["total_descuentos"])
        mes = {r["trabajador"]: r["pago_mes"] for r in pagos.pago_mensual(self.c)}
        self.assertAlmostEqual(d["total"], mes["Ana"])                       # coincide con Pago Mensual
        # consecutivo: si escribir() falla, el número no se gasta
        def falla(_):
            raise ValueError("disco lleno")
        with self.assertRaises(ValueError):
            pagos.emitir_colilla(self.c, self.ana, falla, hoy=hoy)
        self.assertEqual(pagos.emitir_colilla(self.c, self.ana, lambda _: None, hoy=hoy)["numero"], 2)
        # sin pagos en el mes abierto no hay colilla
        with self.assertRaisesRegex(ValueError, "no tiene pagos"):
            pagos.emitir_colilla(self.c, self.luis, lambda _: None, hoy=hoy)

    def test_sin_recargo_extras_valen_cero_como_en_excel(self):
        pagos.registrar_pago(self.c, "2026-11-03", self.ana, 8, 3)
        self.assertAlmostEqual(pagos.listar_pagos(self.c)[0]["pago_dia"], 80_000 * 0.92)

    def test_pago_mensual_incluye_todos_y_filtra(self):
        pagos.registrar_pago(self.c, "2026-11-03", self.ana, 8)
        pagos.registrar_pago(self.c, "2026-11-04", self.ana, 4)
        mens = {r["trabajador"]: r["pago_mes"] for r in pagos.pago_mensual(self.c)}
        self.assertEqual(mens.keys(), {"Ana", "Luis"})
        self.assertAlmostEqual(mens["Ana"], 120_000 * 0.92)
        self.assertEqual(mens["Luis"], 0)
        self.assertEqual(len(pagos.listar_pagos(self.c, empleado_id=self.luis)), 0)

    def test_cierre_congela_y_reinicia(self):
        pagos.registrar_pago(self.c, "2026-11-03", self.ana, 8)
        cid = pagos.cerrar_mes(self.c, "Noviembre:2026")
        self.assertEqual(pagos.listar_cierres(self.c)[0]["nombre"], "Noviembre-2026")
        self.assertEqual(pagos.listar_pagos(self.c), [])               # mes abierto vacío
        self.assertEqual(len(pagos.listar_pagos(self.c, cierre_id=cid)), 1)
        # el salario cambia después: el cierre no se altera
        pagos.guardar_empleado(self.c, "Ana", 9_999_999, "Operaria", "123", id=self.ana)
        self.assertAlmostEqual(pagos.listar_pagos(self.c, cierre_id=cid)[0]["pago_dia"], 80_000 * 0.92)
        with self.assertRaises(ValueError):
            pagos.cerrar_mes(self.c, "Otro")        # nada abierto
        pagos.registrar_pago(self.c, "2026-12-01", self.ana, 1)
        with self.assertRaises(ValueError):
            pagos.cerrar_mes(self.c, "noviembre-2026")   # nombre repetido (sin distinguir mayúsculas)
        with self.assertRaises(ValueError):
            pagos.eliminar_pago(self.c, pagos.listar_pagos(self.c, cierre_id=cid)[0]["id"])

    def test_validaciones(self):
        with self.assertRaises(ValueError):
            pagos.guardar_empleado(self.c, "ana", 1, "", None)          # nombre duplicado
        with self.assertRaises(ValueError):
            pagos.registrar_pago(self.c, "03/11/2026", self.ana, 8)     # fecha inválida
        pagos.registrar_pago(self.c, "2026-11-03", self.ana, 8)
        pagos.eliminar_empleado(self.c, self.ana)                       # con pagos -> desactiva
        self.assertEqual([e["nombre"] for e in pagos.listar_empleados(self.c)], ["Luis"])

    def test_readmitir_trabajador_desactivado(self):
        pagos.registrar_pago(self.c, "2026-11-03", self.ana, 8)
        pagos.eliminar_empleado(self.c, self.ana)                       # queda inactiva
        # por nombre (sin mayúsculas): reactiva el mismo registro con los datos nuevos
        id2 = pagos.guardar_empleado(self.c, "ANA", 3_150_000, "Supervisora", "123")
        self.assertEqual(id2, self.ana)
        emp = {e["id"]: e for e in pagos.listar_empleados(self.c)}[self.ana]
        self.assertEqual((emp["nombre"], emp["cargo"], emp["salario"]), ("ANA", "Supervisora", 3_150_000))
        self.assertEqual(len(pagos.listar_pagos(self.c, empleado_id=self.ana)), 1)   # historial intacto
        # por cédula, aunque cambie el nombre
        pagos.eliminar_empleado(self.c, self.ana)
        self.assertEqual(pagos.guardar_empleado(self.c, "Ana María", 1, "", "123"), self.ana)
        # un trabajador activo sigue sin poder duplicarse
        with self.assertRaises(ValueError):
            pagos.guardar_empleado(self.c, "Luis", 1)

    def test_valores_negativos_dan_mensaje_claro(self):
        for kw in ({"horas": -1}, {"horas": 8, "horas_extras": -1}, {"horas": 8, "bonificaciones": -1},
                   {"horas": 8, "auxilio_transporte": -1}, {"horas": 8, "deducciones": -1}):
            with self.assertRaisesRegex(ValueError, "negativ"):
                pagos.registrar_pago(self.c, "2026-11-03", self.ana, **kw)
        with self.assertRaisesRegex(ValueError, "negativ"):
            pagos.guardar_recargo(self.c, "Nuevo", -0.1)
        self.assertEqual(pagos.listar_pagos(self.c), [])


def _m(texto):
    """'2026-11-01 10:00' -> datetime, para fijar el momento de un movimiento en las pruebas."""
    return datetime.strptime(texto, "%Y-%m-%d %H:%M")


class InventarioTest(unittest.TestCase):
    def setUp(self):
        self.c = conectar(":memory:")
        inv.guardar_producto(self.c, "A1", "Tornillo", saldo_inicial=10, costo=100)
        inv.guardar_producto(self.c, "B2", "Tuerca", saldo_inicial=0, costo=50)
        inv.guardar_producto(self.c, "C3", "Arandela", saldo_inicial=5, costo=10)

    def test_resumen_y_referencias(self):
        inv.registrar_movimiento(self.c, "A1", entrada=5)
        inv.registrar_movimiento(self.c, "A1", salida=3)
        inv.registrar_movimiento(self.c, "B2", salida=4)      # queda en -4
        inv.registrar_movimiento(self.c, "C3", salida=5)      # queda en 0
        r = {f["codigo"]: f for f in inv.resumen(self.c)}
        self.assertEqual(r["A1"]["disponible"], 12)                          # 5-3+10
        self.assertEqual(r["A1"]["valor_inventario"], 1200)
        ref = inv.referencias(self.c)
        self.assertEqual((ref["con_stock"], ref["en_cero"], ref["negativas"]), (1, 1, 1))
        self.assertEqual(ref["total_unidades"], 12 - 4 + 0)
        self.assertEqual(ref["producto_mas_stock"], "Tornillo")
        self.assertEqual(ref["producto_menos_stock"], "Tuerca")
        self.assertAlmostEqual(ref["pct_con_stock"], 1 / 3)
        self.assertEqual([t["producto"] for t in inv.top_stock(self.c, 2)], ["Tornillo", "Arandela"])

    def test_fecha_y_hora_del_reloj(self):
        antes = datetime.now().replace(second=0, microsecond=0)
        inv.registrar_movimiento(self.c, "A1", entrada=1)
        despues = datetime.now()
        m = inv.listar_movimientos(self.c)[0]
        guardado = _m(f"{m['fecha']} {m['hora']}")
        self.assertTrue(antes <= guardado <= despues)

    def test_migracion_agrega_hora_a_bases_viejas(self):
        import os, sqlite3, tempfile
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "vieja.db")
            v = sqlite3.connect(ruta)
            v.executescript("""CREATE TABLE producto(id INTEGER PRIMARY KEY, codigo TEXT, nombre TEXT,
                                   saldo_inicial REAL, costo REAL);
                               CREATE TABLE movimiento(id INTEGER PRIMARY KEY, fecha TEXT, producto_id INTEGER,
                                   entrada REAL, salida REAL, observaciones TEXT);
                               INSERT INTO producto VALUES (1,'A1','Tornillo',0,0);
                               INSERT INTO movimiento VALUES (1,'2026-10-01',1,3,0,'');""")
            v.commit()
            v.close()
            c = conectar(ruta)
            m = inv.listar_movimientos(c)
            self.assertEqual((len(m), m[0]["hora"]), (1, ""))
            # sin hora cuenta como 00:00: entra en un filtro que empieza ese día a medianoche
            self.assertEqual(len(inv.listar_movimientos(c, desde="2026-10-01 00:00", hasta="2026-10-01 00:00")), 1)
            c.close()

    def test_filtros_movimientos(self):
        inv.registrar_movimiento(self.c, "A1", entrada=1, momento=_m("2026-10-31 10:00"))
        inv.registrar_movimiento(self.c, "B2", entrada=1, momento=_m("2026-11-05 10:00"))
        inv.registrar_movimiento(self.c, "A1", salida=1, momento=_m("2026-11-30 10:00"))
        codigos = lambda **f: [m["codigo"] for m in inv.listar_movimientos(self.c, **f)]
        self.assertEqual(len(codigos()), 3)
        self.assertEqual(codigos(texto="tuer"), ["B2"])                  # por nombre, sin mayúsculas
        self.assertEqual(codigos(texto="a1"), ["A1", "A1"])               # por código
        self.assertEqual(codigos(desde="2026-11-01", hasta="2026-11-30"), ["A1", "B2"])   # días completos
        self.assertEqual(codigos(texto="tornillo", desde="2026-11-01"), ["A1"])

    def test_filtro_por_hora(self):
        for h in ("07:59", "08:00", "12:00", "12:01"):
            inv.registrar_movimiento(self.c, "A1", entrada=1, momento=_m(f"2026-11-05 {h}"))
        horas = lambda **f: sorted(m["hora"] for m in inv.listar_movimientos(self.c, **f))
        self.assertEqual(horas(desde="2026-11-05 08:00", hasta="2026-11-05 12:00"), ["08:00", "12:00"])
        self.assertEqual(horas(desde="2026-11-05 12:01"), ["12:01"])
        with self.assertRaises(ValueError):
            inv.listar_movimientos(self.c, desde="2026-11-05 25:00")

    def test_resumen_con_filtros(self):
        inv.registrar_movimiento(self.c, "A1", entrada=5, momento=_m("2026-10-15 09:00"))
        inv.registrar_movimiento(self.c, "A1", entrada=2, salida=1, momento=_m("2026-11-10 09:00"))
        inv.registrar_movimiento(self.c, "A1", entrada=3, momento=_m("2026-11-10 18:00"))
        inv.registrar_movimiento(self.c, "A1", salida=4, momento=_m("2026-12-01 09:00"))
        # sin filtros coincide con la vista que usa el dashboard
        vista = [dict(r) for r in self.c.execute("SELECT * FROM v_resumen ORDER BY codigo")]
        self.assertEqual([dict(r) for r in inv.resumen(self.c)], vista)
        a1 = inv.resumen(self.c, texto="torn", desde="2026-11-01", hasta="2026-11-30")
        self.assertEqual(len(a1), 1)
        self.assertEqual((a1[0]["entradas"], a1[0]["salidas"]), (5, 1))          # solo noviembre
        self.assertEqual(a1[0]["disponible"], 10 + 5 + 2 - 1 + 3)                # saldo al 30-nov
        self.assertEqual(a1[0]["valor_inventario"], 19 * 100)
        # con hora: el 10-nov a las 12:00 aún no había entrado lo de las 18:00
        a1 = inv.resumen(self.c, texto="A1", desde="2026-11-10 00:00", hasta="2026-11-10 12:00")[0]
        self.assertEqual((a1["entradas"], a1["disponible"]), (2, 10 + 5 + 2 - 1))

    def test_validaciones(self):
        with self.assertRaises(ValueError):
            inv.registrar_movimiento(self.c, "ZZ", entrada=1)
        with self.assertRaises(ValueError):
            inv.registrar_movimiento(self.c, "A1")
        with self.assertRaises(ValueError):
            inv.guardar_producto(self.c, "a1", "Duplicado")
        with self.assertRaisesRegex(ValueError, "negativ"):
            inv.guardar_producto(self.c, "D4", "Clavo", costo=-1)


if __name__ == "__main__":
    unittest.main()
