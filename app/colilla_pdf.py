"""PDF de la colilla de pago. Solo presenta los datos de pagos.datos_colilla (no calcula nada).
Usa Qt (QTextDocument + QPdfWriter); necesita una QGuiApplication/QApplication creada."""
import re
from datetime import date
from html import escape
from pathlib import Path

import shiboken6
from PySide6.QtCore import QMarginsF, QSizeF
from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument


def pesos(v) -> str:
    """1234567 -> '$ 1.234.567' (formato colombiano, sin decimales)."""
    return "$ " + f"{round(v):,}".replace(",", ".")


def _fecha(iso) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def nombre_archivo(d) -> str:
    """'Colilla_0001_Maria_Perez.pdf' (sin caracteres inválidos en Windows)."""
    limpio = re.sub(r'[\\/:*?"<>|]+', "", d["nombre"]).strip().replace(" ", "_")
    return f"Colilla_{d['numero']:04d}_{limpio}.pdf"


def carpeta_colillas(conn) -> Path:
    """Carpeta 'Colillas' junto al archivo de la base de datos."""
    archivo = conn.execute("PRAGMA database_list").fetchone()["file"]
    base = Path(archivo).parent if archivo else Path.home() / "SalariosInventario"
    return base / "Colillas"


def html_colilla(d) -> str:
    e = lambda v: escape(str(v))
    fila = lambda a, va, b, vb: (f"<tr><td>{a}</td><td class='n'>{pesos(va)}</td>"
                                 f"<td>{b}</td><td class='n'>{pesos(vb)}</td></tr>")
    return f"""
<html><head><style>
  body {{ font-family: Arial, sans-serif; font-size: 10pt; color: #1f2328; }}
  h1 {{ font-size: 16pt; margin: 0 0 4px 0; }}
  .sub {{ color: #57606a; }}
  table.datos td {{ padding: 2px 12px 2px 0; }}
  table.datos td.k {{ font-weight: bold; }}
  table.t {{ border-collapse: collapse; margin-top: 14px; }}
  table.t th {{ background: #d0d7de; padding: 6px; font-size: 11pt; }}
  table.t td {{ padding: 6px; }}
  td.n {{ text-align: right; }}
  tr.tot td {{ font-weight: bold; background: #f0f3f6; }}
  tr.neto td {{ font-weight: bold; font-size: 12pt; background: #d0d7de; }}
</style></head><body>
<h1>Colilla de Pago</h1>
<table class="datos">
  <tr><td class="k">Periodo de pago:</td><td>{_fecha(d['periodo_desde'])} al {_fecha(d['periodo_hasta'])}</td></tr>
  <tr><td class="k">Colilla N.º:</td><td>{d['numero']:04d}</td></tr>
  <tr><td class="k">Nombre del empleado:</td><td>{e(d['nombre'])}</td></tr>
  <tr><td class="k">Cédula:</td><td>{e(d['cedula'])}</td></tr>
  <tr><td class="k">Cargo:</td><td>{e(d['cargo'])}</td></tr>
  <tr><td class="k">Salario:</td><td>{pesos(d['salario'])}</td></tr>
</table>
<table class="t" width="100%" border="1" cellspacing="0" style="border-color:#8c959f">
  <tr><th colspan="2">Ingresos</th><th colspan="2">Descuentos</th></tr>
  {fila("Pago mensual", d['pago_mensual'], "Salud", d['salud'])}
  {fila("Auxilio de transporte", d['auxilio_transporte'], "Pensión", d['pensiones'])}
  {fila("Bonificaciones", d['bonificaciones'], "Deducciones", d['deducciones'])}
  <tr class="tot"><td>Total ingresos</td><td class="n">{pesos(d['total_ingresos'])}</td>
      <td>Total descuentos</td><td class="n">{pesos(d['total_descuentos'])}</td></tr>
  <tr class="neto"><td colspan="3">Total a pagar</td><td class="n">{pesos(d['total'])}</td></tr>
</table>
<p class="sub">Generada el {date.today().strftime('%d/%m/%Y')}</p>
</body></html>"""


def escribir_pdf(d, ruta) -> Path:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    pdf = QPdfWriter(str(ruta))
    pdf.setResolution(96)   # el PDF es vectorial; 96 hace que las medidas del HTML se vean como en pantalla
    pdf.setPageLayout(QPageLayout(QPageSize(QPageSize.Letter), QPageLayout.Portrait,
                                  QMarginsF(20, 20, 20, 20), QPageLayout.Millimeter))
    pdf.setTitle(f"Colilla de Pago {d['numero']:04d} - {d['nombre']}")
    doc = QTextDocument()
    doc.setHtml(html_colilla(d))
    doc.setPageSize(QSizeF(pdf.width(), pdf.height()))   # área útil de la hoja; sin número de página
    doc.print_(pdf)
    shiboken6.delete(pdf)   # cierra el archivo ya (si no, queda bloqueado hasta que Python lo libere)
    if not ruta.exists():
        raise ValueError(f"No se pudo crear el PDF en {ruta}.")
    return ruta
