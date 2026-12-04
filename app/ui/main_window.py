"""Ventana principal: pantalla de Entrada (como la hoja oculta 'Entrada') + módulos."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMainWindow, QPushButton, QStackedWidget, QVBoxLayout,
                               QWidget)

from .inventario_view import InventarioView
from .pagos_view import PagosView


class MainWindow(QMainWindow):
    def __init__(self, conn):
        super().__init__()
        self.conn = conn
        self.setWindowTitle("Salarios e Inventario")
        self.resize(1100, 640)
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.pagos = PagosView(conn)
        self.inventario = InventarioView(conn)
        self.stack.addWidget(self._entrada())                              # 0
        self.stack.addWidget(self._con_volver(self.pagos))                 # 1
        self.stack.addWidget(self._con_volver(self.inventario))            # 2

    def _entrada(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setAlignment(Qt.AlignCenter)
        titulo = QLabel("¿Qué deseas gestionar?")
        titulo.setStyleSheet("font-size:22px;font-weight:bold")
        titulo.setAlignment(Qt.AlignCenter)
        lay.addWidget(titulo)
        fila = QHBoxLayout()
        # (texto, pantalla, color, color al pasar el mouse)
        for texto, idx, color, hover in (("PAGOS", 1, "#2e7d32", "#1b5e20"),
                                         ("INVENTARIO", 2, "#1565c0", "#0d47a1")):
            b = QPushButton(texto)
            b.setMinimumSize(220, 90)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton{{font-size:18px;font-weight:bold;color:white;background:{color};"
                f"border:none;border-radius:8px}}"
                f"QPushButton:hover{{background:{hover}}}")
            b.clicked.connect(lambda _=False, i=idx: self._ir(i))
            fila.addWidget(b)
        lay.addLayout(fila)
        return w

    def _con_volver(self, vista):
        w = QWidget()
        lay = QVBoxLayout(w)
        volver = QPushButton("← Volver a Entrada")
        volver.clicked.connect(lambda: self._ir(0))
        lay.addWidget(volver, alignment=Qt.AlignLeft)
        lay.addWidget(vista)
        return w

    def _ir(self, i):
        if i == 1:
            self.pagos.refrescar()
        elif i == 2:
            self.inventario.refrescar()
        self.stack.setCurrentIndex(i)
