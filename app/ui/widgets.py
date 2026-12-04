"""Widgets reutilizables: tabla de solo lectura, diálogo de formulario, barras y tarjetas."""
from PySide6.QtCore import QDate, QDateTime, Qt, QTime
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDateTimeEdit, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

TAMANO_LETRA_TABLA = 12  # puntos; súbelo o bájalo para cambiar el tamaño de todas las tablas


def fmt(v, kind="num"):
    if v is None:
        return ""
    if kind == "money":
        return f"$ {v:,.0f}"
    if kind == "num":
        return f"{v:,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else f"{v:,}"
    if kind == "pct":
        return f"{v:.0%}"
    return str(v)


class Tabla(QTableWidget):
    """Tabla de solo lectura. columnas = [(titulo, clave, tipo)], tipo: txt|num|money|pct."""

    def __init__(self, columnas):
        super().__init__(0, len(columnas))
        self.columnas = columnas
        self.setHorizontalHeaderLabels([c[0] for c in columnas])
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setAlternatingRowColors(True)
        self.horizontalHeader().setStretchLastSection(True)
        self.verticalHeader().setVisible(False)
        letra = self.font()
        letra.setPointSize(TAMANO_LETRA_TABLA)
        self.setFont(letra)
        self.horizontalHeader().setFont(letra)
        self.verticalHeader().setDefaultSectionSize(self.fontMetrics().height() + 12)

    def cargar(self, filas):
        self.setRowCount(len(filas))
        for i, f in enumerate(filas):
            for j, (_, clave, tipo) in enumerate(self.columnas):
                it = QTableWidgetItem(fmt(f[clave], tipo))
                if tipo != "txt":
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if j == 0:
                    it.setData(Qt.UserRole, f["id"] if "id" in f.keys() else None)
                self.setItem(i, j, it)
        self.resizeColumnsToContents()
        self.horizontalHeader().setStretchLastSection(True)

    def id_seleccionado(self):
        fila = self.currentRow()
        if fila < 0:
            return None
        return self.item(fila, 0).data(Qt.UserRole)


class FormDialog(QDialog):
    """campos = [(clave, etiqueta, tipo, extra)]
    tipo: txt | num | date | combo (extra = [(texto, valor)])
        | calc (texto calculado, solo lectura; extra = fn(datos) -> texto, se recalcula con cada cambio).
    valores = dict inicial. Los campos 'calc' no se devuelven en datos()."""

    def __init__(self, titulo, campos, valores=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(360)
        valores = valores or {}
        self._w = {}
        self._calc = []   # [(QLabel, fn)]
        form = QFormLayout()
        for clave, etiqueta, tipo, extra in campos:
            v = valores.get(clave)
            if tipo == "num":
                w = QDoubleSpinBox()
                w.setRange(0, 1e12)
                w.setDecimals(2)
                w.setGroupSeparatorShown(True)
                w.setValue(float(v or 0))
                w.valueChanged.connect(self._recalcular)
            elif tipo == "date":
                w = QDateEdit(QDate.currentDate() if v is None else QDate.fromString(str(v), Qt.ISODate))
                w.setCalendarPopup(True)
                w.setDisplayFormat("yyyy-MM-dd")
                w.dateChanged.connect(self._recalcular)
            elif tipo == "combo":
                w = QComboBox()
                for texto, valor in extra:
                    w.addItem(texto, valor)
                if v is not None:
                    w.setCurrentIndex(max(w.findData(v), 0))
                w.currentIndexChanged.connect(self._recalcular)
            elif tipo == "calc":
                w = QLabel()
                self._calc.append((w, extra))
                form.addRow(etiqueta, w)
                continue
            else:
                w = QLineEdit("" if v is None else str(v))
                w.textChanged.connect(self._recalcular)
            self._w[clave] = (w, tipo)
            form.addRow(etiqueta, w)
        self._recalcular()
        botones = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(botones)

    def _recalcular(self, *_):
        if not self._calc:
            return
        d = self.datos()
        for lbl, fn in self._calc:
            lbl.setText(fn(d))

    def datos(self):
        out = {}
        for clave, (w, tipo) in self._w.items():
            if tipo == "num":
                out[clave] = w.value()
            elif tipo == "date":
                out[clave] = w.date().toString(Qt.ISODate)
            elif tipo == "combo":
                out[clave] = w.currentData()
            else:
                out[clave] = w.text().strip()
        return out


def pedir(parent, titulo, campos, valores=None):
    dlg = FormDialog(titulo, campos, valores, parent)
    return dlg.datos() if dlg.exec() == QDialog.Accepted else None


def aviso(parent, texto):
    QMessageBox.warning(parent, "Aviso", texto)


def intentar(parent, fn, *args, **kw):
    """Ejecuta fn y muestra el ValueError del núcleo como mensaje. Devuelve (ok, resultado)."""
    try:
        return True, fn(*args, **kw)
    except ValueError as e:
        aviso(parent, str(e))
        return False, None


def confirmar(parent, texto):
    return QMessageBox.question(parent, "Confirmar", texto) == QMessageBox.Yes


class Filtros(QWidget):
    """Barra de filtros: texto (código o producto) y rango opcional de fecha y hora.
    Llama a al_cambiar() cada vez que cambia algo."""

    def __init__(self, al_cambiar):
        super().__init__()
        self._al_cambiar = al_cambiar
        self._limpiando = False
        self.texto = QLineEdit()
        self.texto.setPlaceholderText("Buscar por código o producto…")
        self.texto.setClearButtonEnabled(True)
        self.texto.setMinimumWidth(240)
        self.usar_fechas = QCheckBox("Desde:")
        hoy = QDate.currentDate()
        self.desde = QDateTimeEdit(QDateTime(QDate(hoy.year(), hoy.month(), 1), QTime(0, 0)))
        self.hasta = QDateTimeEdit(QDateTime(hoy, QTime(23, 59)))
        for d in (self.desde, self.hasta):
            d.setCalendarPopup(True)
            d.setDisplayFormat("yyyy-MM-dd  HH:mm")
            d.setEnabled(False)
            d.dateTimeChanged.connect(self._cambio)
        self.usar_fechas.toggled.connect(self._activar_fechas)
        self.texto.textChanged.connect(self._cambio)
        limpiar = QPushButton("Limpiar filtros")
        limpiar.clicked.connect(self.limpiar)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.texto)
        lay.addSpacing(12)
        lay.addWidget(self.usar_fechas)
        lay.addWidget(self.desde)
        lay.addWidget(QLabel("Hasta:"))
        lay.addWidget(self.hasta)
        lay.addWidget(limpiar)
        lay.addStretch()

    def _activar_fechas(self, activo):
        self.desde.setEnabled(activo)
        self.hasta.setEnabled(activo)
        self._cambio()

    def _cambio(self, *_):
        if not self._limpiando:
            self._al_cambiar()

    def limpiar(self):
        self._limpiando = True   # un solo refresco en vez de uno por campo
        self.texto.clear()
        self.usar_fechas.setChecked(False)
        self._limpiando = False
        self._al_cambiar()

    def valores(self):
        """dict con texto, desde, hasta ('YYYY-MM-DD HH:MM' o None) para pasar a inventario.*"""
        f = self.usar_fechas.isChecked()
        formato = "yyyy-MM-dd HH:mm"
        return {"texto": self.texto.text(),
                "desde": self.desde.dateTime().toString(formato) if f else None,
                "hasta": self.hasta.dateTime().toString(formato) if f else None}


class Tarjeta(QFrame):
    def __init__(self, titulo):
        super().__init__()
        self.setFrameShape(QFrame.StyledPanel)
        self.setStyleSheet("QFrame{background:#fff;border:1px solid #d0d7de;border-radius:6px}")
        self._t = QLabel(titulo)
        self._t.setStyleSheet("color:#57606a;font-size:11px;border:none")
        self._v = QLabel("-")
        self._v.setStyleSheet("color:#1f2328;font-size:20px;font-weight:bold;border:none")
        lay = QVBoxLayout(self)
        lay.addWidget(self._t)
        lay.addWidget(self._v)

    def set(self, texto, alerta=False):
        self._v.setText(texto)
        color = "#cf222e" if alerta else "#1f2328"
        self._v.setStyleSheet(f"color:{color};font-size:20px;font-weight:bold;border:none")


class BarrasH(QWidget):
    """Barras horizontales simples (top de stock). datos = [(etiqueta, valor)]."""

    def __init__(self):
        super().__init__()
        self.datos = []
        self.setMinimumHeight(260)

    def set_datos(self, datos):
        self.datos = list(datos)
        self.update()

    def paintEvent(self, _):
        if not self.datos:
            return
        p = QPainter(self)
        n = len(self.datos)
        alto = self.height() / n
        maximo = max(abs(v) for _, v in self.datos) or 1
        izq = min(180, self.width() // 3)
        for i, (et, v) in enumerate(self.datos):
            y = i * alto
            p.setPen(QColor("#1f2328"))
            p.drawText(0, int(y), izq - 6, int(alto), Qt.AlignRight | Qt.AlignVCenter, et)
            ancho = (self.width() - izq - 70) * abs(v) / maximo
            p.fillRect(int(izq), int(y + alto * 0.2), int(ancho), int(alto * 0.6),
                       QColor("#cf222e" if v < 0 else "#0969da"))
            p.drawText(int(izq + ancho + 6), int(y), 64, int(alto), Qt.AlignLeft | Qt.AlignVCenter, fmt(v))
        p.end()
