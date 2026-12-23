"""Point d'entrée de l'exécutable EDEN.exe (PyInstaller)."""
import sys

from eden.main import main

if __name__ == "__main__":
    sys.exit(main())
