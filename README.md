# Salarios e Inventario

Aplicación de escritorio que reemplaza el libro de Excel de salarios e inventario. Tiene dos módulos:

- **Pagos:** registra los pagos diarios de cada trabajador, calcula el total del mes y cierra los meses.
- **Inventario:** registra entradas y salidas de productos y muestra el stock disponible, su valor y un dashboard.

Los datos se guardan en una base SQLite local, así que ya no se copian hojas ni se ejecutan macros.

## Instalación y ejecución

Requiere Python 3.11 o superior.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
python main.py
```

### Ejecutable (.exe)

En vez de usar la terminal, puedes abrir el ejecutable (.exe) con doble clic. No necesita Python instalado y se puede copiar a otro computador con Windows. Tarda unos segundos en abrir.

Para volver a generarlo después de cambiar el código:

```bash
.venv\Scripts\python.exe -m pip install pyinstaller
.venv\Scripts\python.exe -m PyInstaller --noconfirm SalariosInventario.spec
```

La base de datos se crea automáticamente en una carpeta de la app dentro de la carpeta del usuario. Para respaldar los datos basta con copiar el archivo de la base.

## Cómo funciona

### Pantalla de Entrada

Al abrir la app aparece la pantalla inicial con dos botones: **PAGOS** e **INVENTARIO**. Cada módulo tiene un botón *← Volver a Entrada*.

### Módulo Pagos

| Pestaña | Para qué sirve |
|---|---|
| **Datos Empleado** | Agregar, editar o eliminar trabajadores (cédula, nombre, salario, cargo). Muestra el *Valor Hora* calculado. Si un trabajador ya tiene pagos, al eliminarlo solo se desactiva para conservar el historial; si luego se agrega de nuevo con el mismo nombre o cédula, se reactiva con sus pagos anteriores. |
| **Datos Recargo** | Tipos de hora o recargo y su porcentaje (nocturno, extra diurna, dominical, etc.). Vienen precargados los recargos del Excel. |
| **Pagos** | Registrar o eliminar pagos diarios del mes abierto. El selector *Trabajador* filtra la tabla y muestra el total de lo filtrado. |
| **Pago Mensual** | Total a pagar por trabajador en el periodo elegido, y los botones **Cerrar mes** y **Colilla de Pago**. |

**Cálculos** (iguales a los del Excel):

- Valor Hora = Salario ÷ 210
- Pago Día = Valor Hora × Horas + (1 + % recargo) × Valor Hora × Horas extras + Bonificaciones + Auxilio de transporte − Deducciones − Salud − Pensiones
- Si no se elige tipo de recargo, las horas extras valen 0.
- Salud = 4% y Pensiones = 4% de lo devengado (Valor Hora × Horas + (1 + % recargo) × Valor Hora × Horas extras), sin contar bonificaciones, auxilio ni deducciones. Se muestran al registrar el pago y como columnas en *Pagos* y *Pago Mensual*, y **se restan** del Pago Día.

El valor hora, el recargo y los % de salud y pensiones se guardan con cada pago en el momento de registrarlo. Así, si después cambias el salario de alguien o el porcentaje de un recargo, los pagos ya registrados no cambian.

**Cierre de mes:** en *Pago Mensual* → *Cerrar mes*, escribe un nombre (se sugiere el mes y año actual, p. ej. "Noviembre 2026"). Todos los pagos abiertos quedan guardados bajo ese cierre y la pestaña *Pagos* queda vacía para el mes siguiente. Los pagos de un mes cerrado ya no se pueden eliminar. Para consultar un mes anterior, elígelo en el selector *Periodo* de *Pago Mensual*.

**Colilla de Pago:** en *Pago Mensual* (con *Periodo* = *Mes abierto*), selecciona un trabajador y pulsa *Colilla de Pago*. Se crea un PDF con:

- Periodo de pago (del día 1 del mes a hoy), número de colilla consecutivo, nombre, cédula, cargo y salario.
- Tabla **Ingresos** (pago mensual = horas + extras con recargo, auxilio de transporte, bonificaciones) y **Descuentos** (salud, pensión, deducciones), con sus totales y el **Total a pagar** (= Pago Mes).

Los PDF se guardan en la carpeta *Colillas*, junto a la base de datos (el nombre lleva el número de colilla y el del trabajador), y se abren solos. El número nunca se repite y cada colilla emitida queda registrada en la base con los valores impresos.

### Módulo Inventario

| Pestaña | Para qué sirve |
|---|---|
| **Producto** | Agregar, editar o eliminar productos (código, nombre, saldo inicial, costo unitario). Un producto con movimientos no se puede eliminar. |
| **Registro** | Registrar entradas y salidas con observaciones. La fecha y la hora se toman automáticamente del reloj del equipo al guardar (no se escriben). Cada movimiento debe tener una entrada o una salida. |
| **Resumen** | Por producto: entradas, salidas, disponible y valor del inventario. |
| **Dashboard** | Total de unidades, valor total, cuántas referencias tienen stock, están en cero o en negativo, el producto con más y con menos stock, y un gráfico con el top 10 por stock. Los valores negativos se resaltan como alerta. |

**Cálculos:**

- Disponible = Saldo inicial + Entradas − Salidas
- Valor inventario = Disponible × Costo unitario

**Filtros** (pestañas *Registro* y *Resumen*):

- **Buscar:** escribe parte del código o del nombre del producto (no distingue mayúsculas).
- **Desde / Hasta:** marca la casilla y elige fecha y hora de inicio y de fin (por ejemplo, del 2026-11-05 08:00 al 2026-11-05 12:00). Los dos extremos se incluyen.
- En *Resumen* con Desde/Hasta, las entradas y salidas son solo las del periodo, y el disponible y el valor son el saldo en el momento *Hasta*.
- *Limpiar filtros* vuelve a mostrar todo. El *Dashboard* siempre muestra el inventario completo.

## Pruebas

```bash
.venv\Scripts\python.exe -m unittest discover -s tests -t .
```
