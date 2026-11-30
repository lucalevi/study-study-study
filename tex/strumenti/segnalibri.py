#!/usr/bin/env python3
"""Aggiunge a build/libro.pdf segnalibri, indice cliccabile e metadati.

Lavora sul PDF gia' compilato: il testo e l'impaginazione non cambiano.
Legge titoli e numeri di pagina da build/libro.toc e controlla che ogni
voce corrisponda alla pagina: se qualcosa non torna si ferma senza scrivere.

Va rilanciato dopo ogni compilazione (da tex/):

    pip install pikepdf pdfplumber     # una volta sola
    latexmk
    python3 strumenti/segnalibri.py
"""
import os
import re
import sys
import unicodedata

try:
    import pdfplumber
    import pikepdf
except ImportError:
    sys.exit("Servono due librerie: pip install pikepdf pdfplumber")

TEX = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PDF = os.path.join(TEX, "build", "libro.pdf")
TOC = os.path.join(TEX, "build", "libro.toc")

TITOLO = "Studiare per la vita"
AUTORE = "Luca “lucalevi” Iacolettig"


def stretto(testo):
    """Solo lettere e cifre, minuscole: per confrontare TOC e pagine."""
    testo = unicodedata.normalize("NFKC", testo).lower()
    return "".join(c for c in testo if c.isalnum())


def romano(s):
    valori = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
    tot = 0
    for a, b in zip(s, s[1:] + " "):
        tot += -valori[a] if valori.get(b, 0) > valori[a] else valori[a]
    return tot


def leggi_toc():
    riga = re.compile(r"\\contentsline \{(part|chapter|section)\}\{(.*)\}\{([0-9ivxlc]+)\}\{[^{}]*\}%")
    voci = []
    with open(TOC, encoding="utf-8") as f:
        for r in f:
            m = riga.match(r.strip())
            if not m:
                if r.startswith("\\contentsline"):
                    sys.exit(f"Riga dell'indice non riconosciuta: {r}")
                continue
            livello, titolo, pagina = m.groups()
            numero = ""
            n = re.match(r"\\numberline \{([^}]*)\}(.*)", titolo)
            if n:
                numero, titolo = n.groups()
            n = re.match(r"([IVXL]+)\\hspace \{1em\}(.*)", titolo)
            if n:
                numero, titolo = n.groups()
            if "\\" in titolo:
                sys.exit(f"Comando TeX non gestito nel titolo: {titolo}")
            titolo = titolo.replace("``", "“").replace("''", "”").replace("'", "’").replace("~", " ")
            voci.append(dict(livello=livello, numero=numero, titolo=titolo, pagina=pagina))
    return voci


def main():
    voci = leggi_toc()
    with pdfplumber.open(PDF) as doc:
        testi = {}

        def righe(i):
            if i not in testi:
                testi[i] = doc.pages[i].extract_text_lines()
            return testi[i]

        # inizio della numerazione araba: la prima testatina «N studiare per la vita»
        # dopo le pagine in numeri romani
        scarto = None
        for i in range(len(doc.pages)):
            r = righe(i)
            if r:
                m = re.match(r"(\d+)studiareperlavita$", stretto(r[0]["text"]))
                if m:
                    scarto = i - (int(m.group(1)) - 1)
                    break
        if scarto is None:
            sys.exit("Non trovo l'inizio della numerazione araba.")

        for v in voci:
            p = v["pagina"]
            v["indice"] = scarto + int(p) - 1 if p.isdigit() else romano(p) - 1
            pagina = stretto(" ".join(x["text"] for x in righe(v["indice"])))
            # i titoli lunghi vanno a capo con il trattino: basta l'inizio
            if stretto(v["titolo"])[:8] not in pagina:
                sys.exit(f"«{v['titolo']}» non e' a pagina {p}.")

        # le righe dell'indice, per renderle cliccabili
        inizio = next(i for i in range(40) if righe(i) and stretto(righe(i)[0]["text"]) == "indice")
        collegamenti, k, attesa = [], 0, []
        i = inizio
        while k < len(voci) and i < scarto:
            altezza = float(doc.pages[i].height)
            for n, r in enumerate(righe(i)):
                if r["top"] < 60 and i != inizio:      # testatina
                    continue
                v = voci[k] if k < len(voci) else None
                if v is None:
                    break
                # nell'indice stampato le sezioni non hanno numero, le parti non hanno pagina
                num = "" if v["livello"] == "section" else v["numero"]
                atteso = stretto(num + v["titolo"] + ("" if v["livello"] == "part" else v["pagina"]))
                prova = stretto("".join(x["text"] for x in attesa + [r]))
                if not atteso.startswith(prova):
                    attesa = []
                    prova = stretto(r["text"])
                    if not atteso.startswith(prova) or not prova:
                        continue
                attesa.append(r)
                if prova == atteso:
                    rett = [min(x["x0"] for x in attesa) - 2, altezza - max(x["bottom"] for x in attesa) - 1,
                            max(x["x1"] for x in attesa) + 2, altezza - min(x["top"] for x in attesa) + 1]
                    collegamenti.append((i, rett, v["indice"]))
                    k, attesa = k + 1, []
            i += 1
        if k != len(voci):
            sys.exit(f"Indice: trovate {k} voci su {len(voci)} (ferma a «{voci[k]['titolo']}»).")

    with pikepdf.open(PDF, allow_overwriting_input=True) as pdf:
        def vai(i):
            return pikepdf.Array([pdf.pages[i].obj, pikepdf.Name.Fit])

        per_pagina = {}
        for i, rett, meta in collegamenti:
            per_pagina.setdefault(i, []).append(pdf.make_indirect(pikepdf.Dictionary(
                Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link,
                Rect=pikepdf.Array([round(x, 2) for x in rett]),
                Border=pikepdf.Array([0, 0, 0]), F=4, Dest=vai(meta))))
        for i, note in per_pagina.items():
            pdf.pages[i].obj.Annots = pikepdf.Array(note)   # sostituisce: si puo' rilanciare

        with pdf.open_outline() as outline:
            outline.root.clear()
            parte = capitolo = None
            outline.root.append(pikepdf.OutlineItem("Indice", destination=vai(inizio)))
            for v in voci:
                nome = v["titolo"]
                if v["livello"] == "part":
                    nome = f"Parte {v['numero']} — {nome}"
                elif v["numero"]:
                    pref = "Appendice " if v["livello"] == "chapter" and v["numero"].isalpha() else ""
                    nome = f"{pref}{v['numero']}. {nome}"
                voce = pikepdf.OutlineItem(nome, destination=vai(v["indice"]))
                voce.is_closed = v["livello"] == "chapter"
                if v["livello"] == "part":
                    outline.root.append(voce)
                    parte = voce
                elif v["livello"] == "chapter":
                    # dentro una parte solo i capitoli numerati con una cifra:
                    # congedo, appendici e bibliografia stanno in cima
                    if not v["numero"].isdigit():
                        parte = None
                    (parte.children if parte else outline.root).append(voce)
                    capitolo = voce
                else:
                    capitolo.children.append(voce)

        # numeri di pagina del lettore uguali a quelli stampati
        pdf.Root.PageLabels = pikepdf.Dictionary(Nums=pikepdf.Array([
            0, pikepdf.Dictionary(S=pikepdf.Name("/r")),
            scarto, pikepdf.Dictionary(S=pikepdf.Name("/D"), St=1)]))
        pdf.Root.PageMode = pikepdf.Name.UseOutlines
        pdf.Root.Lang = pikepdf.String("it-IT")
        pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
        with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
            meta["dc:title"] = TITOLO
            meta["dc:creator"] = [AUTORE]
            meta["dc:language"] = ["it-IT"]
        pdf.docinfo["/Title"] = TITOLO
        pdf.docinfo["/Author"] = AUTORE
        pdf.save(PDF)

    print(f"Fatto: {len(voci) + 1} segnalibri, {len(collegamenti)} voci dell'indice cliccabili.")


if __name__ == "__main__":
    main()
