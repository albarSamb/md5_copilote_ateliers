"""Fictive workbooks shaped like Bruno's quote tracking and planning files, shared by several test modules."""

BANNER = "DONNÉES FICTIVES"
QUOTE_HEADER = ["N°", "date", "client", "ville", "objet", "montant", "TVA?", "statut", "relance", "remarque"]
TARIFF_HEADER = ["réf", "désignation", "prix achat HT", "prix vente", "fournisseur", "MAJ"]


def write_quote_workbook(path, quote_rows, tariff_rows, notes=True):
    """Fictive workbook shaped like Bruno's: banner on row 1, column names on row 2."""
    from openpyxl import Workbook

    workbook = Workbook()
    quotes = workbook.active
    quotes.title = "suivi devis 2026 (vrai)"
    quotes.append([BANNER])
    quotes.append(QUOTE_HEADER)
    for row in quote_rows:
        quotes.append(row)
    tariffs = workbook.create_sheet("tarifs perso")
    tariffs.append([BANNER])
    tariffs.append(TARIFF_HEADER)
    for row in tariff_rows:
        tariffs.append(row)
    if notes:
        workbook.create_sheet("Feuil3").append(["code portail fictif", "0000"])
    workbook.save(path)
    return path


QUOTE_ROWS = [
    ["D2026-001", "17/02/2026", "Mme Durand", "Angers", "Fenêtre PVC 2 vantaux", 612, "5,5 RGE", "signé", None, None],
    [None] * 10,
    ["D2", "3/03", "M. LEROY", "Trélazé", "Fenêtre PVC 2 vantaux, Store banne", 1300, "?", "ok", None, None],
    ["D2", "3/03", "M. LEROY", "Trélazé", "Fenêtre PVC 2 vantaux, Store banne", 1300, "?", "ok", None, "DOUBLON"],
]
TARIFF_ROWS = [["FEN-PVC-2V", "Fenêtre PVC 2 vantaux", 379.44, 612, "FenêtrAlu", "?"]]

PLANNING_HEADER = ["semaine", "jour", "équipe", "client", "adresse", "ouvrage", "heures prévues", "heures réelles",
                   "note"]
PLANNING_ROWS = [
    ["S2", "mer", "Kevin + Théo", "Mme Durand", "Angers", "Fenêtre PVC 2 vantaux", 8, 12, "client absent"],
    ["S2", "lundi", "Bruno", "M. LEROY", "Trélazé", "Store banne", 16, None, None],
    [None] * 9,
    ["S99", "lun", "Kevin", "M. Leroy", "Angers", "Fenêtre PVC 2 vantaux", 6, 8, None],
]


def write_planning_workbook(path, rows):
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "planning poses"
    sheet.append([BANNER])
    sheet.append(PLANNING_HEADER)
    for row in rows:
        sheet.append(row)
    workbook.save(path)
    return path
