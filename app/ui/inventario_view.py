"""Pantalla de Inventario: Productos, Registro, Resumen y Dashboard."""
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QPushButton, QTabWidget, QVBoxLayout, QWidget)

from .. import inventario as inv
from .widgets import BarrasH, Filtros, Tabla, Tarjeta, aviso, confirmar, fmt, intentar, pedir


def _btn(texto, fn):
    b = QPushButton(texto)
    b.clicked.connect(fn)
    return b


class InventarioView(QTabWidget):
    def __init__(self, conn):
        super().__init__()
        self.conn = conn
        self._prod = self._tab_productos()
        self._reg = self._tab_registro()
        self._res = self._tab_resumen()
        self._dash = self._tab_dashboard()
        self.currentChanged.connect(lambda _: self.refrescar())
        self.refrescar()

    def _pestana(self, titulo, tabla, botones, filtros=None):
        w = QWidget()
        lay = QVBoxLayout(w)
        if filtros is not None:
            lay.addWidget(filtros)
        barra = QHBoxLayout()
        for b in botones:
            barra.addWidget(b)
        barra.addStretch()
        lay.addLayout(barra)
        lay.addWidget(tabla)
        self.addTab(w, titulo)
        return tabla

    # --- Productos (+ costo) ---
    def _tab_productos(self):
        t = Tabla([("Código", "codigo", "txt"), ("Producto", "nombre", "txt"),
                   ("Saldo inicial", "saldo_inicial", "num"), ("Costo", "costo", "money")])
        return self._pestana("Producto", t, [
            _btn("Agregar", lambda: self._editar_prod(None)),
            _btn("Editar", lambda: self._editar_prod(t.id_seleccionado())),
            _btn("Eliminar", self._borrar_prod)])

    def _editar_prod(self, id):
        vals = dict(self.conn.execute("SELECT * FROM producto WHERE id=?", (id,)).fetchone()) if id else None
        d = pedir(self, "Producto", [("codigo", "Código", "txt", None), ("nombre", "Producto", "txt", None),
                                     ("saldo_inicial", "Saldo inicial", "num", None),
                                     ("costo", "Costo unitario", "num", None)], vals)
        if d:
            ok, _ = intentar(self, inv.guardar_producto, self.conn, d["codigo"], d["nombre"],
                             d["saldo_inicial"], d["costo"], id)
            if ok:
                self.refrescar()

    def _borrar_prod(self):
        id = self._prod.id_seleccionado()
        if id and confirmar(self, "¿Eliminar el producto?"):
            ok, _ = intentar(self, inv.eliminar_producto, self.conn, id)
            if ok:
                self.refrescar()

    # --- Registro de movimientos ---
    def _tab_registro(self):
        t = Tabla([("Fecha", "fecha", "txt"), ("Hora", "hora", "txt"), ("Código", "codigo", "txt"),
                   ("Producto", "producto", "txt"), ("Entrada", "entrada", "num"), ("Salida", "salida", "num"),
                   ("Observaciones", "observaciones", "txt")])
        self.filtro_reg = Filtros(self._cargar_registro)
        return self._pestana("Registro", t, [_btn("Registrar movimiento", self._nuevo_mov),
                                             _btn("Eliminar", self._borrar_mov)], self.filtro_reg)

    def _cargar_registro(self):
        self._reg.cargar(inv.listar_movimientos(self.conn, **self.filtro_reg.valores()))

    def _nuevo_mov(self):
        prods = [(f"{p['codigo']} - {p['nombre']}", p["codigo"]) for p in inv.listar_productos(self.conn)]
        if not prods:
            aviso(self, "Primero agrega productos.")
            return
        # La fecha y la hora las pone el reloj del equipo al guardar.
        d = pedir(self, "Movimiento", [("codigo", "Producto", "combo", prods),
                                       ("entrada", "Entrada", "num", None), ("salida", "Salida", "num", None),
                                       ("observaciones", "Observaciones", "txt", None)])
        if d:
            ok, _ = intentar(self, inv.registrar_movimiento, self.conn, d["codigo"],
                             d["entrada"], d["salida"], d["observaciones"])
            if ok:
                self.refrescar()

    def _borrar_mov(self):
        id = self._reg.id_seleccionado()
        if id and confirmar(self, "¿Eliminar el movimiento?"):
            inv.eliminar_movimiento(self.conn, id)
            self.refrescar()

    # --- Resumen ---
    def _tab_resumen(self):
        t = Tabla([("Código", "codigo", "txt"), ("Producto", "producto", "txt"),
                   ("Entradas", "entradas", "num"), ("Salidas", "salidas", "num"),
                   ("Disponible", "disponible", "num"), ("Costo unit.", "costo_unitario", "money"),
                   ("Valor inventario", "valor_inventario", "money")])
        self.filtro_res = Filtros(self._cargar_resumen)
        nota = QLabel("Con Desde/Hasta: entradas y salidas son las del periodo; disponible y valor, "
                      "el saldo en el momento 'Hasta'.")
        nota.setStyleSheet("color:#57606a")
        return self._pestana("Resumen", t, [nota], self.filtro_res)

    def _cargar_resumen(self):
        self._res.cargar(inv.resumen(self.conn, **self.filtro_res.valores()))

    # --- Dashboard ---
    def _tab_dashboard(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        grid = QGridLayout()
        nombres = ["Total unidades", "Valor total inventario", "Referencias totales", "Con stock",
                   "En cero", "En negativo", "Más stock", "Menos stock"]
        self.tarjetas = {n: Tarjeta(n) for n in nombres}
        for i, t in enumerate(self.tarjetas.values()):
            grid.addWidget(t, i // 4, i % 4)
        lay.addLayout(grid)
        lay.addWidget(QLabel("Top 10 por stock disponible"))
        self.barras = BarrasH()
        lay.addWidget(self.barras)
        self.addTab(w, "Dashboard")
        return w

    def _cargar_dashboard(self):
        r = inv.referencias(self.conn)
        T = self.tarjetas
        T["Total unidades"].set(fmt(r["total_unidades"]))
        T["Valor total inventario"].set(fmt(r["valor_total"], "money"))
        T["Referencias totales"].set(fmt(r["referencias_totales"]))
        T["Con stock"].set(f"{r['con_stock']}  ({fmt(r['pct_con_stock'], 'pct')})")
        T["En cero"].set(f"{r['en_cero']}  ({fmt(r['pct_en_cero'], 'pct')})")
        T["En negativo"].set(f"{r['negativas']}  ({fmt(r['pct_negativas'], 'pct')})", alerta=r["negativas"] > 0)
        T["Más stock"].set(f"{r['producto_mas_stock'] or '-'}  ({fmt(r['stock_maximo'])})")
        T["Menos stock"].set(f"{r['producto_menos_stock'] or '-'}  ({fmt(r['stock_minimo'])})",
                             alerta=r["stock_minimo"] < 0)
        self.barras.set_datos((f["producto"], f["disponible"]) for f in inv.top_stock(self.conn, 10))

    def refrescar(self):
        self._prod.cargar(inv.listar_productos(self.conn))
        self._cargar_registro()
        self._cargar_resumen()
        self._cargar_dashboard()
