"""Pantalla de Pagos: Empleados, Recargos, Pagos del mes (filtro por trabajador) y Resumen/Cierre."""
from datetime import date

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QInputDialog, QLabel, QPushButton, QTabWidget,
                               QVBoxLayout, QWidget)

from .. import colilla_pdf, pagos
from .widgets import Tabla, aviso, confirmar, fmt, intentar, pedir

MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
         "Septiembre", "Octubre", "Noviembre", "Diciembre"]


def _barra(*botones):
    lay = QHBoxLayout()
    for b in botones:
        lay.addWidget(b)
    lay.addStretch()
    return lay


def _btn(texto, fn):
    b = QPushButton(texto)
    b.clicked.connect(fn)
    return b


class PagosView(QTabWidget):
    def __init__(self, conn):
        super().__init__()
        self.conn = conn
        self._emp = self._tab_empleados()
        self._rec = self._tab_recargos()
        self._pag = self._tab_pagos()
        self._res = self._tab_resumen()
        self.refrescar()

    # --- helpers de pestaña ---
    def _pestana(self, titulo, tabla, botones, extra_top=None):
        w = QWidget()
        lay = QVBoxLayout(w)
        if extra_top is not None:
            lay.addLayout(extra_top)
        lay.addLayout(_barra(*botones))
        lay.addWidget(tabla)
        self.addTab(w, titulo)
        return tabla

    # --- Empleados ---
    def _tab_empleados(self):
        t = Tabla([("Cédula", "cedula", "txt"), ("Trabajador", "nombre", "txt"),
                   ("Salario", "salario", "money"), ("Cargo", "cargo", "txt"),
                   ("Valor Hora", "valor_hora", "money")])
        return self._pestana("Datos Empleado", t, [
            _btn("Agregar", lambda: self._editar_emp(None)),
            _btn("Editar", lambda: self._editar_emp(t.id_seleccionado())),
            _btn("Eliminar", self._borrar_emp)])

    def _campos_emp(self):
        return [("nombre", "Trabajador", "txt", None), ("cedula", "Cédula", "txt", None),
                ("salario", "Salario", "num", None), ("cargo", "Cargo", "txt", None)]

    def _editar_emp(self, id):
        vals = None
        if id is not None:
            vals = dict(self.conn.execute("SELECT * FROM empleado WHERE id=?", (id,)).fetchone())
        d = pedir(self, "Empleado", self._campos_emp(), vals)
        if d:
            ok, _ = intentar(self, pagos.guardar_empleado, self.conn, d["nombre"], d["salario"],
                             d["cargo"], d["cedula"], id)
            if ok:
                self.refrescar()

    def _borrar_emp(self):
        id = self._emp.id_seleccionado()
        if id and confirmar(self, "¿Eliminar al trabajador? (si tiene pagos solo se desactiva)"):
            pagos.eliminar_empleado(self.conn, id)
            self.refrescar()

    # --- Recargos ---
    def _tab_recargos(self):
        t = Tabla([("Tipo de Hora o Recargo", "nombre", "txt"), ("% Recargo", "porcentaje", "pct"),
                   ("Recargo Numérico", "numerico", "num")])
        return self._pestana("Datos Recargo", t, [
            _btn("Agregar", lambda: self._editar_rec(None)),
            _btn("Editar", lambda: self._editar_rec(t.id_seleccionado()))])

    def _editar_rec(self, id):
        vals = None
        if id is not None:
            r = self.conn.execute("SELECT * FROM recargo WHERE id=?", (id,)).fetchone()
            vals = {"nombre": r["nombre"], "porcentaje": r["porcentaje"] * 100}
        d = pedir(self, "Recargo", [("nombre", "Tipo", "txt", None),
                                    ("porcentaje", "% Recargo (ej. 25)", "num", None)], vals)
        if d:
            ok, _ = intentar(self, pagos.guardar_recargo, self.conn, d["nombre"], d["porcentaje"] / 100, id)
            if ok:
                self.refrescar()

    # --- Pagos del mes abierto ---
    def _tab_pagos(self):
        self.filtro = QComboBox()
        self.filtro.currentIndexChanged.connect(self._cargar_pagos)
        top = QHBoxLayout()
        top.addWidget(QLabel("Trabajador:"))
        top.addWidget(self.filtro)
        top.addStretch()
        t = Tabla([("Fecha", "fecha", "txt"), ("Cédula", "cedula", "txt"), ("Trabajador", "trabajador", "txt"),
                   ("Valor Hora", "valor_hora", "money"), ("Horas", "horas", "num"),
                   ("H. Extras", "horas_extras", "num"), ("Tipo de recargo", "tipo_recargo", "txt"),
                   ("Recargo", "factor_recargo", "num"), ("Bonif.", "bonificaciones", "money"),
                   ("Aux. Transp.", "auxilio_transporte", "money"), ("Deducc.", "deducciones", "money"),
                   ("Salud", "salud", "money"), ("Pensiones", "pensiones", "money"),
                   ("Pago Día", "pago_dia", "money")])
        self.lbl_total = QLabel()
        tabla = self._pestana("Pagos", t, [_btn("Registrar pago", self._nuevo_pago),
                                           _btn("Eliminar pago", self._borrar_pago), self.lbl_total], top)
        return tabla

    def _nuevo_pago(self):
        emps = [(e["nombre"], e["id"]) for e in pagos.listar_empleados(self.conn)]
        recs = [("(sin recargo)", None)] + [(r["nombre"], r["id"]) for r in pagos.listar_recargos(self.conn)]
        if not emps:
            aviso(self, "Primero agrega trabajadores.")
            return
        d = pedir(self, "Registrar pago", [
            ("fecha", "Fecha", "date", None), ("empleado_id", "Trabajador", "combo", emps),
            ("horas", "Horas trabajadas", "num", None), ("horas_extras", "Horas extras", "num", None),
            ("recargo_id", "Tipo de recargo", "combo", recs), ("bonificaciones", "Bonificaciones", "num", None),
            ("auxilio_transporte", "Auxilio de transporte", "num", None),
            ("deducciones", "Deducciones", "num", None),
            ("salud", "Salud (4%)", "calc", lambda d: self._previa(d, 0)),
            ("pensiones", "Pensiones (4%)", "calc", lambda d: self._previa(d, 1))])
        if d:
            ok, _ = intentar(self, pagos.registrar_pago, self.conn, d["fecha"], d["empleado_id"], d["horas"],
                             d["horas_extras"], d["recargo_id"], d["bonificaciones"],
                             d["auxilio_transporte"], d["deducciones"])
            if ok:
                self.refrescar()

    def _previa(self, d, i):
        """Texto de salud (i=0) o pensiones (i=1) para el formulario, según lo escrito hasta ahora."""
        try:
            valores = pagos.vista_previa_salud_pensiones(self.conn, d["empleado_id"], d["horas"],
                                                         d["horas_extras"], d["recargo_id"])
        except ValueError:
            return "-"
        return fmt(valores[i], "money")

    def _borrar_pago(self):
        id = self._pag.id_seleccionado()
        if id and confirmar(self, "¿Eliminar el pago seleccionado?"):
            intentar(self, pagos.eliminar_pago, self.conn, id)
            self.refrescar()

    def _cargar_pagos(self):
        filas = pagos.listar_pagos(self.conn, self.filtro.currentData())
        self._pag.cargar(filas)
        self.lbl_total.setText(f"   Total mostrado: {fmt(sum(f['pago_dia'] for f in filas), 'money')}")

    # --- Resumen mensual y cierre ---
    def _tab_resumen(self):
        self.periodo = QComboBox()
        self.periodo.currentIndexChanged.connect(self._cargar_resumen)
        top = QHBoxLayout()
        top.addWidget(QLabel("Periodo:"))
        top.addWidget(self.periodo)
        top.addStretch()
        t = Tabla([("Trabajador", "trabajador", "txt"), ("Salud", "salud", "money"),
                   ("Pensiones", "pensiones", "money"), ("Pago Mes", "pago_mes", "money")])
        self.lbl_mes = QLabel()
        return self._pestana("Pago Mensual", t, [_btn("Cerrar mes", self._cerrar),
                                                 _btn("Colilla de Pago", self._colilla), self.lbl_mes], top)

    def _colilla(self):
        if self.periodo.currentData() is not None:
            aviso(self, "La colilla se genera con los pagos del mes abierto. Elige 'Mes abierto' en Periodo.")
            return
        emp = self._res.id_seleccionado()
        if emp is None:
            aviso(self, "Selecciona un trabajador en la tabla.")
            return
        carpeta = colilla_pdf.carpeta_colillas(self.conn)
        escribir = lambda d: colilla_pdf.escribir_pdf(d, carpeta / colilla_pdf.nombre_archivo(d))
        ok, d = intentar(self, pagos.emitir_colilla, self.conn, emp, escribir)
        if ok:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(carpeta / colilla_pdf.nombre_archivo(d))))

    def _cargar_resumen(self):
        filas = pagos.pago_mensual(self.conn, self.periodo.currentData())
        self._res.cargar(filas)
        total = lambda k: fmt(sum(f[k] for f in filas), "money")
        self.lbl_mes.setText(f"   Total: {total('pago_mes')}    Salud: {total('salud')}"
                             f"    Pensiones: {total('pensiones')}")

    def _cerrar(self):
        hoy = date.today()
        sugerido = f"{MESES[hoy.month - 1]} {hoy.year}"
        nombre, ok = QInputDialog.getText(self, "Cerrar mes", "Nombre del mes a cerrar:", text=sugerido)
        if ok and confirmar(self, f"Se cerrará '{nombre}' y se reiniciarán los pagos abiertos. ¿Continuar?"):
            ok2, _ = intentar(self, pagos.cerrar_mes, self.conn, nombre)
            if ok2:
                self.refrescar()

    # --- refresco general ---
    def refrescar(self):
        self._emp.cargar(pagos.listar_empleados(self.conn))
        self._rec.cargar(pagos.listar_recargos(self.conn))

        actual = self.filtro.currentData()
        self.filtro.blockSignals(True)
        self.filtro.clear()
        self.filtro.addItem("(Todos)", None)
        for e in pagos.listar_empleados(self.conn):
            self.filtro.addItem(e["nombre"], e["id"])
        self.filtro.setCurrentIndex(max(self.filtro.findData(actual), 0))
        self.filtro.blockSignals(False)
        self._cargar_pagos()

        actual = self.periodo.currentData()
        self.periodo.blockSignals(True)
        self.periodo.clear()
        self.periodo.addItem("Mes abierto", None)
        for c in pagos.listar_cierres(self.conn):
            self.periodo.addItem(c["nombre"], c["id"])
        self.periodo.setCurrentIndex(max(self.periodo.findData(actual), 0))
        self.periodo.blockSignals(False)
        self._cargar_resumen()
