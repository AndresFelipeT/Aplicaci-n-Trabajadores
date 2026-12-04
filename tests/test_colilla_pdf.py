import tempfile
import unittest
from datetime import date
from pathlib import Path

import shiboken6
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QApplication

from app import colilla_pdf, pagos
from app.db import conectar

_app = QApplication.instance() or QApplication([])


class ColillaPdfTest(unittest.TestCase):
    def test_pdf_contiene_los_datos(self):
        c = conectar(":memory:")
        e = pagos.guardar_empleado(c, "María Pérez", 2_100_000, "Operaria", "1023456789")
        pagos.registrar_pago(c, "2026-11-03", e, 8, bonificaciones=50_000, auxilio_transporte=162_000)
        with tempfile.TemporaryDirectory() as tmp:
            rutas = []
            d = pagos.emitir_colilla(
                c, e, lambda d: rutas.append(colilla_pdf.escribir_pdf(d, Path(tmp) / colilla_pdf.nombre_archivo(d))),
                hoy=date(2026, 11, 15))
            self.assertEqual(rutas[0].name, "Colilla_0001_María_Pérez.pdf")
            doc = QPdfDocument()
            doc.load(str(rutas[0]))
            self.assertEqual(doc.pageCount(), 1)
            texto = doc.getAllText(0).text()
            shiboken6.delete(doc)          # libera el archivo para poder borrar la carpeta temporal
        for esperado in ("Colilla de Pago", "01/11/2026 al 15/11/2026", "0001", "María Pérez", "1023456789",
                         "Operaria", "$ 2.100.000", "Ingresos", "Descuentos", "Pago mensual", "$ 80.000",
                         "Auxilio de transporte", "$ 162.000", "Bonificaciones", "$ 50.000", "Salud", "$ 3.200",
                         "Pensión", "Deducciones", "Total ingresos", "$ 292.000", "Total descuentos", "$ 6.400",
                         "Total a pagar", "$ 285.600"):
            self.assertIn(esperado, texto)
        self.assertEqual(d["total"], 285_600)

    def test_formato_y_carpeta(self):
        self.assertEqual(colilla_pdf.pesos(1234567.4), "$ 1.234.567")
        self.assertEqual(colilla_pdf.nombre_archivo({"numero": 12, "nombre": 'Ana: "La" Jefe'}),
                         "Colilla_0012_Ana_La_Jefe.pdf")
        with tempfile.TemporaryDirectory() as tmp:
            c = conectar(Path(tmp) / "datos.db")
            self.assertEqual(colilla_pdf.carpeta_colillas(c), Path(tmp) / "Colillas")
            c.close()


if __name__ == "__main__":
    unittest.main()
