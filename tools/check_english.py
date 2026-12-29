#!/usr/bin/env python3
"""Fail when primary user-facing copy contains Spanish words.

Historical planning/reference documents and localization resources are not
part of this gate: it only reads the files listed below.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ['README.md', 'CHANGELOG.md', 'install.ps1', 'installer.py']
STRONG = {'números', 'objetivos', 'senales', 'usuarios', 'ajuste', 'página', 'estrategia', 'configuración', 'mientras', 'gráficos', 'ordenes', 'veces', 'grafico', 'pagina', 'objetivo', 'teclado', 'usuario', 'versión', 'resultados', 'aunque', 'porque', 'guardar', 'archivos', 'configuracion', 'desde', 'numeros', 'señal', 'compra', 'gráfico', 'función', 'precios', 'carreras', 'senal', 'señales', 'ejecución', 'velocidad', 'análisis', 'funcion', 'histórico', 'segun', 'ajustes', 'estrategias', 'número', 'despues', 'páginas', 'carrera', 'resultado', 'seguridad', 'siempre', 'puede', 'también', 'ejecucion', 'cuentas', 'hasta', 'instalación', 'tambien', 'proyecto', 'según', 'numero', 'cuenta', 'después', 'venta', 'paginas', 'órdenes', 'graficos', 'archivo', 'instalacion', 'ventana', 'precio', 'aplicación', 'falta', 'solo', 'descargar', 'carpeta', 'emuladores', 'dispositivo', 'teléfono', 'modelo'}
WORDS = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+")


def _base(root=None):
    return Path(root) if root is not None else ROOT


def check(root=None):
    """Every Spanish finding under `root`, as `file:line: ...` strings."""
    base = _base(root)
    failures = []
    for relative in FILES:
        path = base / relative
        if not path.exists():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            prose = re.sub(r"--[a-z][a-z0-9-]*", "", line)
            hits = sorted({word.lower() for word in WORDS.findall(prose)} & STRONG)
            if hits:
                failures.append(f"{relative}:{number}: Spanish {', '.join(hits)}: {line.strip()[:100]}")
    return failures


def clean_files(root=None):
    """How many of the gated files exist under `root`."""
    base = _base(root)
    return len([f for f in FILES if (base / f).exists()])


def main(root=None):
    failures = check(root)
    if failures:
        print(f"English copy check failed: {len(failures)} finding(s)")
        for finding in failures[:40]:
            print(f"  {finding}")
        return 1
    print(f"English copy check: {clean_files(root)} file(s) clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
