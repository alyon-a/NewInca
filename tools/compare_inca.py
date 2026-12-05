# -*- coding: utf-8 -*-
"""Сверка расчёта newINCA с выгрузкой INCA (Excel).

    python tools\\compare_inca.py <проект.ipj> <выгрузка INCA.xlsx> [--algo inca|classic] [-v]

INCA выгружает количественный анализ в .xlsx ("All results in weight%"):
строки — спектры, столбцы — элементы в массовых процентах.  Скрипт считает тот
же проект своим алгоритмом и печатает расхождение по каждому элементу: среднее,
среднеквадратичное, относительную ошибку и худший случай.  С `-v` печатаются
все пары значений.

Запускается из исходников (нужен openpyxl: pip install openpyxl); в сборку
.exe этот скрипт не входит.
"""
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

SYMS = ["O", "Na", "Mg", "Al", "Si", "P", "S", "Cl", "K", "Ca", "Ti", "V",
        "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Rb", "Sr", "C", "F"]


def read_inca_xlsx(path):
    """{(site, 'Spectrum n'): {symbol: wt%}} из выгрузки INCA."""
    try:
        import openpyxl
    except ImportError:
        raise SystemExit("нужен openpyxl (pip install openpyxl): сверка читает "
                         "выгрузку INCA в .xlsx")
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.worksheets[0]
    out, site, hdr = {}, None, None
    for r in ws.iter_rows(values_only=True):
        if not r:
            continue
        if isinstance(r[0], str) and r[0].startswith("Site:"):
            site = r[0].split(":", 1)[1].strip()
        elif r[0] == "Spectrum":
            hdr = list(r)
        elif isinstance(r[0], str) and r[0].startswith("Spectrum ") and hdr:
            d = {}
            for k, v in zip(hdr, r):
                if k in (None, "Spectrum", "In stats.", "Total"):
                    continue
                try:
                    d[k] = float(v)
                except (TypeError, ValueError):
                    d[k] = 0.0
            out[(site, r[0])] = d
    return out


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 1
    import inca_ipj as I
    import analysis as A
    import quant as Q
    import pipeline

    ipj, xlsx = argv[1], argv[2]
    algo = None
    prof_slug = None
    if "--algo" in argv:
        algo = argv[argv.index("--algo") + 1]
    if "--profile" in argv:
        prof_slug = argv[argv.index("--profile") + 1]
    verbose = "-v" in argv

    ref = read_inca_xlsx(xlsx)
    proj = I.Project(ipj)
    prof, reason = pipeline.resolve_profile(proj.format, prof_slug)
    std = A.load_standards(cal_dir=prof.path)
    print("калибровка: %s (%s)" % (prof.title, prof.slug))
    print("метод     : %s" % (Q.algorithm() if algo is None else algo))
    print("элементов в выгрузке INCA: %d, спектров: %d"
          % (len({s for v in ref.values() for s in v}), len(ref)))

    rows, per = [], {}
    for s in proj.samples:
        for f in s.fovs:
            for idx, sp in enumerate(f.spectra, 1):
                key = (f.name(), "Spectrum %d" % idx)
                got = ref.get(key)
                if not got:
                    continue
                comp, ox, det = A.quantify_spectrum(sp, std, algorithm=algo,
                                                    cal_dir=prof.path)
                tot = sum(comp.values()) or 1.0
                for sym in SYMS:
                    if sym not in got:      # INCA did not analyse this element
                        continue
                    a = got.get(sym) or 0.0
                    b = (comp.get(sym) or 0.0) / tot * 100
                    rows.append((key[0], key[1], sym, a, b))
                    per.setdefault(sym, []).append((a, b))
                    if verbose and max(a, b) >= 1.0:
                        print("%-6s %-10s %-3s %7.2f %7.2f %+6.2f"
                              % (key[0], key[1], sym, a, b, b - a))

    print("\n  эл   n   INCA  newINCA   d(средн)   rms    отн.%   макс|d|")
    rel = []
    for sym in SYMS:
        v = per.get(sym)
        if not v:
            continue
        d = [b - a for a, b in v]
        ma = sum(a for a, _b in v) / len(v)
        mb = sum(b for _a, b in v) / len(v)
        rms = (sum(x * x for x in d) / len(d)) ** 0.5
        r = [abs(x) / a for x, (a, _b) in zip(d, v) if a >= 0.5]
        rel.extend(r)
        print("  %-3s %3d %6.2f %7.2f %+9.2f %7.2f %7.1f %8.2f"
              % (sym, len(v), ma, mb, mb - ma, rms,
                 100 * sum(r) / len(r) if r else 0.0, max(abs(x) for x in d)))
    if rel:
        rel.sort()
        print("\nотносительная ошибка по всем парам (элемент >= 0.5 мас.%):")
        print("  медиана %.1f %%, среднее %.1f %%, 90-й процентиль %.1f %%"
              % (100 * rel[len(rel) // 2], 100 * sum(rel) / len(rel),
                 100 * rel[int(0.9 * len(rel))]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
