# Salarios e Inventario (app de escritorio)

Reemplazo en Python del libro `Salarios_Trabajadores.xlsm` (módulos Pagos e Inventario).

## Convenciones
- Python 3.11+, SQLite (`sqlite3` estándar), UI con PySide6. Explicaciones breves y precisas.
- Toda la lógica de negocio vive en `app/db.py`, `app/pagos.py`, `app/inventario.py`; la UI (`app/ui/`) solo llama a esas funciones y muestra `ValueError` al usuario.
- Los cálculos se definen una vez en SQL (`v_pago`, `v_resumen`); las vistas previas en Python (`pagos.vista_previa_salud_pensiones`) deben coincidir (hay test).
- Pruebas: `.venv\Scripts\python.exe -m unittest discover -s tests -t .` (test_colilla_pdf necesita PySide6 del venv)
- Ejecutar: `python main.py` (datos en `~/SalariosInventario/datos.db`).

## Equivalencias con el Excel
- Valor Hora = Salario / 210 (`db.HORAS_MES`).
- Pago Día = VH·Horas + (1+%recargo)·VH·HorasExtras + Bonif + Auxilio − Deducciones − Salud − Pensiones. Sin tipo de recargo, las horas extras valen 0 (igual que en Excel).
- Salud / Pensiones = 4% c/u (`db.PCT_SALUD`, `db.PCT_PENSIONES`, congelados por pago) del devengado (VH·Horas + factor·VH·Extras). Se restan de Pago Día (en v_pago). Vista previa: `pagos.vista_previa_salud_pensiones` (debe coincidir con `v_pago`).
- Colilla de pago: `pagos.datos_colilla` / `emitir_colilla` (pagos del mes abierto, montos redondeados al peso, número = `colilla.id` AUTOINCREMENT, se guarda solo si el PDF se escribió). `app/colilla_pdf.py` solo presenta (QTextDocument + QPdfWriter); PDFs en `Colillas/` junto a la base.
- Las vistas (`db.VISTAS`) se borran y recrean en cada `conectar`, después de `_migrar`.
- `CerrarPagos` → `pagos.cerrar_mes`: marca los pagos abiertos con un `cierre` (ya no se copian hojas).
- Filtro G3 → combo de trabajador; `SincronizarTrabajadores` ya no hace falta (PagoMensual se calcula).
- Hojas Productos + Costos → tabla `producto` (con costo). Hoja Entrada → pantalla inicial.
