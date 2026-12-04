import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.db import conectar
from app.ui.main_window import MainWindow


def main():
    ruta = Path.home() / "SalariosInventario" / "datos.db"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    conn = conectar(ruta)
    app = QApplication(sys.argv)
    ventana = MainWindow(conn)
    ventana.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
