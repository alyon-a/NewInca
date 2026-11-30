# -*- coding: utf-8 -*-
"""
minal.py -- the analyses of a project as a table MINAL opens.

MINAL (Д. В. Доливо-Добровольский, freeware) does not read `.ipj`: it reads
plain text tables.  Its own help (`Import.htm` in MINAL_Rus.chm) fixes the
contract, and this module follows it literally:

  * cells are separated by TAB (0x09), rows by CR+LF, the file extension is
    `.TAB`; the first row is the header, column order is free, at most 255
    columns;
  * the header of an element or oxide is its usual symbol with the case kept
    ("Fe2O3", not "FE2O3"); an empty cell means "not determined" and is *not*
    the same as a measured zero;
  * a few headers have a fixed meaning, recognised by the key strings in
    MINAL.ini -- `Select`, `Samp` (the only mandatory one), `Area`, `Min`,
    `An`, plus every column whose name starts with `X(` or `Y(`: those are
    "type" columns, kept as text, and MINAL uses them as the coordinates of the
    analysis in micrometres to draw the points on a bound image;
  * headers may not contain TAB, a comma or a semicolon;
  * any other column is ignored, and a row that is neither a header nor data is
    kept as a comment (one cell only, no other data in the row).

The encoding is CP1251 without a BOM: the demo table shipped with MINAL is
CP1251, and a Delphi program reads the system ANSI code page.  Characters
outside CP1251 cannot be represented and are replaced by "?" -- the caller is
told which ones.

Images are found by MINAL itself, but only by a fixed rule ("Images.htm"):
the file must sit **next to the table** and be named after the sample and the
field separated by an underscore -- ``<Samp>_<Area>.bmp`` -- and every
character from ``* ? | : / \\ " < > , ;`` and the space is replaced by a
hyphen.  The scale (micrometres per pixel) and the text marks live in
``Images.dat`` in the same folder; without a scale MINAL shows the picture but
cannot put the analyses on it.

Mineral abbreviations are deliberately left out.  Naming a mineral means
calculating its formula, and MINAL does exactly that itself: the point of the
bridge is to hand over *concentrations*, not to duplicate the chemistry.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import analysis

# Characters MINAL replaces with a hyphen in image file names (Images.htm).
BAD_IN_NAME = set('*?|:/\\"<>,; ') | {"\t", "\r", "\n"}

IMAGES_DAT = "Images.dat"

# Columns that are not oxides: elements without a conventional oxide, reported
# as the element itself (mass fraction), exactly as newINCA's table shows them.
ELEMENT_COLUMNS = ("C", "F", "Cl")

# Header prefixes MINAL understands (MINAL.ini: Select=, Sample=, Area=,
# Analysis=, Types=).  The canonical short forms are used, not the long ones.
HEADERS = {"select": "Select", "sample": "Samp", "area": "Area",
           "analysis": "An"}

COORD_DECIMALS = 2          # micrometres; 0.01 um is well below what EDS knows

# A line in the comment block, so a file found on a disk explains itself without
# the project next to it.
NO_MINERALS = ("имена минералов не заполнялись: MINAL рассчитывает формулу сам "
               "(колонка Min будет добавлена автоматически)")


def columns(recs):
    """Oxide and element columns present in the records, in a stable order."""
    seen = set()
    for r in recs:
        if r.get("failed"):
            continue
        for name, value in (r.get("oxides") or {}).items():
            if value > 0:
                seen.add(name)
        for name, value in (r.get("comp") or {}).items():
            if name in ELEMENT_COLUMNS and value > 0:
                seen.add(name)
    oxides = [name for name in analysis.OXIDE_ORDER if name in seen]
    elements = [name for name in ELEMENT_COLUMNS if name in seen]
    return oxides + elements


def coordinates(project, mode="px"):
    """{(fov_id, spectrum_id): (x, y)} for the table.

    ``mode`` picks the columns MINAL is given:

    * ``"px"`` -- pixels, origin in the **lower left corner**, which is what
      MINAL draws points from (``X(pxl)``/``Y(pxl)``, see "Images.htm").  INCA
      stores them from the upper left, so y is flipped with the image height.
    * ``"um"`` -- micrometres from the field width.  MINAL converts those to
      pixels only while a picture is being assigned by hand, so a table with
      µm alone shows no points on a picture that was picked up by name.

    A line scan has dozens of points: its centroid stands for the whole line,
    because a table row has room for one position.  A site without an image or
    without the field-width record yields nothing rather than invented numbers.
    """
    out = {}
    if project is None:
        return out
    for sample in project.samples:
        for fov in sample.fovs:
            if not fov.images:
                continue
            image = fov.images[0]
            width_um = image.field_width_um()
            raster = image.micromap()
            width, height = raster.width, raster.height
            if not width:
                continue
            scale = (width_um / float(width)) if width_um else None
            if mode == "um" and not scale:
                continue
            for sp in fov.spectra:
                pts = sp.points()
                if not pts:
                    continue
                x = sum(p[0] for p in pts) / float(len(pts))
                y = sum(p[1] for p in pts) / float(len(pts))
                if mode == "um":
                    out[(fov.id, sp.id)] = (x * scale, y * scale)
                else:
                    out[(fov.id, sp.id)] = (x, height - y)
    return out


def _cell(value):
    """One cell: a TAB or a line break inside a name would shift the columns."""
    return " ".join(str(value).replace("\t", " ").splitlines())


def rows(recs, coords=None, decimals=3, mode="px"):
    """(header, rows, skipped, warnings) for one table.

    ``recs`` are analysis.analyse_project records.  Failed acquisitions and
    analyses with no oxide at all are left out: MINAL recalculates formula
    units from the concentrations, and an empty row would only make it complain
    about a sum far below 100.  They are returned in ``skipped`` so that the
    caller can say how many and which ones stayed behind.
    """
    coords = coords or {}
    names = columns(recs)
    good, skipped = [], []
    for r in recs:
        if r.get("failed"):
            skipped.append((r.get("site", ""), r.get("spec", ""),
                            "неудачная съёмка"))
        elif not r.get("oxides"):
            skipped.append((r.get("site", ""), r.get("spec", ""),
                            "нет оксидов"))
        else:
            good.append(r)
    has_xy = any((r.get("fov_id"), r.get("spec")) in coords for r in good)

    header = [HEADERS["select"], HEADERS["sample"], HEADERS["area"],
              HEADERS["analysis"]]
    if has_xy:
        header += (["X(pxl)", "Y(pxl)"] if mode == "px" else ["X(um)", "Y(um)"])
    header += names

    rows_out = []
    for r in good:
        row = ["1", _cell(r.get("sample", "")), _cell(r.get("site", "")),
               str(r.get("index", ""))]
        if has_xy:
            xy = coords.get((r.get("fov_id"), r.get("spec")))
            if xy:
                decimals_xy = COORD_DECIMALS if mode == "um" else 1
                row += ["%.*f" % (decimals_xy, xy[0]),
                        "%.*f" % (decimals_xy, xy[1])]
            else:
                row += ["", ""]
        oxides = r.get("oxides") or {}
        comp = r.get("comp") or {}
        for name in names:
            value = oxides.get(name, comp.get(name))
            # absent -> empty cell ("not determined"); present -> a number
            row.append("" if value is None else "%.*f" % (decimals,
                                                          value * 100.0))
        rows_out.append(row)
    warnings = []
    if not rows_out:
        warnings.append("в таблицу не попало ни одного анализа")
    return header, rows_out, skipped, warnings


def text(recs, coords=None, decimals=3, comments=(), mode="px"):
    """The whole .TAB file as a string (cells TAB, rows CR+LF)."""
    header, body, skipped, warnings = rows(recs, coords=coords,
                                           decimals=decimals, mode=mode)
    lines = ["\t".join(header)]
    lines += ["\t".join(row) for row in body]
    notes = [c for c in comments if c]
    if body:
        notes.append(NO_MINERALS)
    if skipped:
        notes.append("не перенесено анализов: %d (%s)"
                     % (len(skipped), "; ".join("%s / %s: %s" % s
                                                for s in skipped[:8])))
        if len(skipped) > 8:
            notes.append("… всего не перенесено %d" % len(skipped))
    notes += warnings
    if body and notes:
        lines.append("")                          # MINAL ignores empty rows
        lines += [_cell(note) for note in notes]
    return "\r\n".join(lines) + "\r\n", {
        "rows": len(body), "columns": header, "skipped": skipped,
        "warnings": warnings}


def encode(data):
    """(bytes in CP1251, characters that had to be replaced)."""
    try:
        return data.encode("cp1251"), []
    except UnicodeEncodeError as e:
        bad = sorted(set(data[e.start:e.end]))
        return data.encode("cp1251", "replace"), bad


def write(recs, path, coords=None, comments=(), decimals=3, mode="px"):
    """Write one .TAB file and return what was written.

    The file is written byte for byte in CP1251 with CR+LF, because that is what
    MINAL reads; the returned dict says how many analyses went in, which stayed
    out, and which characters the encoding could not carry.
    """
    data, info = text(recs, coords=coords, decimals=decimals,
                      comments=comments, mode=mode)
    raw, bad = encode(data)
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(raw)
    info["path"] = os.path.abspath(path)
    info["bytes"] = len(raw)
    info["bad_chars"] = bad
    return info


# --------------------------------------------------------------------------- #
#  pictures: MINAL finds them by name, the scale comes from Images.dat
# --------------------------------------------------------------------------- #
def image_stem(sample, area):
    """``<sample>_<area>`` with MINAL's own character replacement."""
    def clean(text):
        return "".join("-" if ch in BAD_IN_NAME else ch for ch in str(text or ""))
    return "%s_%s" % (clean(sample), clean(area))


def delphi_float(value):
    """The float format MINAL itself writes into Images.dat ("2.63E+0000")."""
    mantissa, exponent = ("%.14E" % float(value)).split("E")
    return "%sE%+05d" % (mantissa, int(exponent))


def pictures(project):
    """One entry per field of view that has a decodable raster.

    ``scale`` is micrometres per pixel, or None when the project does not store
    the field width: MINAL then shows the picture but cannot place analyses on
    it, so the entry is still written without a number.
    """
    out = []
    if project is None:
        return out
    for sample in project.samples:
        for fov in sample.fovs:
            if not fov.images:
                continue
            image = fov.images[0]
            raster = image.micromap()
            if not raster.ok:
                continue
            width_um = image.field_width_um()
            out.append({
                "stem": image_stem(sample.name(), fov.name() or fov.id),
                "raster": raster,
                "scale": (width_um / float(raster.width)
                          if width_um and raster.width else None),
                "sample": sample.name(),
                "area": fov.name() or fov.id,
            })
    return out


def _images_dat_blocks(path):
    """[(name, [raw lines])] from an Images.dat that may already be there."""
    if not os.path.isfile(path):
        return []
    try:
        text = open(path, "rb").read().decode("cp1251")
    except (OSError, UnicodeDecodeError):
        return []
    blocks = []
    for line in text.split("\r\n"):
        if not line:
            continue
        if line.startswith("\t"):
            if blocks:
                blocks[-1][1].append(line)
            continue
        blocks.append((line.split("\t")[0], [line]))
    return blocks


def write_images(project, folder, log=None):
    """Write the rasters MINAL picks up and merge their scales into Images.dat.

    The file is written as 8-bit BMP -- exactly what MINAL stores itself -- and
    sits next to the table, which is where MINAL looks first.  Entries for other
    pictures already in this folder's Images.dat are kept, so exporting a second
    project into the same folder does not lose the first one's scales.
    """
    entries = pictures(project)
    if not entries:
        return []
    os.makedirs(folder, exist_ok=True)
    dat = os.path.join(folder, IMAGES_DAT)
    old = _images_dat_blocks(dat)
    new_names = set(e["stem"] + ".bmp" for e in entries)

    written = []
    for e in entries:
        name = e["stem"] + ".bmp"
        try:
            e["raster"].to_pil().save(os.path.join(folder, name))
            written.append(e)
        except Exception as exc:                     # a broken raster is skipped
            if log:
                log("  картинка %s не записана: %s" % (name, exc))

    blocks = []
    for e in written:
        # only pictures with a known scale go into Images.dat: a name without a
        # number would be a line MINAL has no meaning for
        if e["scale"]:
            name = e["stem"] + ".bmp"
            blocks.append((name, ["%s\t %s" % (name, delphi_float(e["scale"]))]))
    blocks += [(name, lines) for name, lines in old if name not in new_names]

    data = "\r\n".join("\r\n".join(lines) for _name, lines in blocks) + "\r\n"
    raw, bad = encode(data)
    with open(dat, "wb") as fh:
        fh.write(raw)
    for e in written:
        e["file"] = os.path.join(folder, e["stem"] + ".bmp")
    if log:
        scaled = sum(1 for e in written if e["scale"])
        log("Картинки для MINAL: %d шт. рядом с таблицей, масштаб записан для %d"
            % (len(written), scaled))
        for e in written:
            if not e["scale"]:
                log("  нет ширины поля — %s без масштаба (точки не встанут)"
                    % (e["stem"] + ".bmp"))
    return written
