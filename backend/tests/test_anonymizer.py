"""Anonymizer: niente dati personali nel testo finale, ma competenze ed esperienze ancora leggibili."""
import pytest

from app.agents import gemini_client, registry
from app.agents.anonymizer import RegexSpacyLlmAnonymizer
from app.agents.contracts import AnonymizerInput


def anon(text: str, name: str = "Sara Esposito", keep: tuple[str, ...] = ("Python", "SQL")) -> str:
    return RegexSpacyLlmAnonymizer().run(AnonymizerInput(raw_text=text, keep_terms=list(keep), known_names=[name])).anonymized_text


CV = """Sara Esposito
Nata a Napoli il 14/06/1999 · Via Toledo 156, 80134 Napoli · sara.esposito99@example.com · +39 338 214 7765
PROFILO
Data Analyst con 2 anni di esperienza nell'analisi delle vendite e nella creazione di dashboard.
Neolaureata in Economia, appassionata di dati.
ESPERIENZA
2023-oggi  Data Analyst, RetailData S.r.l. (Napoli)
- Analisi delle vendite di 40 punti vendita con Python (pandas, NumPy).
- Dashboard Power BI (DAX, Power Query) usate ogni settimana.
01/09/2021 - 31/12/2022  Stage, Banca del Sud
FORMAZIONE
Laurea Magistrale in Statistica e Data Science, Università Federico II di Napoli, 110/110 (2023)
LINGUE
Italiano (madrelingua) · Inglese C1
"""


def test_personal_data_is_removed():
    out = anon(CV)
    for secret in ("Sara", "Esposito", "1999", "Toledo", "156", "80134", "@", "338", "Nata", "Neolaureata", "appassionata", "madrelingua", "(Napoli)"):
        assert secret not in out, f"{secret!r} e' rimasto in:\n{out}"


def test_skills_studies_and_work_dates_are_kept():
    out = anon(CV)
    for useful in ("Data Analyst con 2 anni di esperienza", "analisi delle vendite", "2023-oggi  Data Analyst, RetailData",
                   "- Analisi delle vendite di 40 punti vendita con Python (pandas, NumPy)", "Dashboard Power BI (DAX, Power Query)",
                   "01/09/2021 - 31/12/2022", "Neolaureato/a in Economia", "Banca del Sud",
                   "Statistica e Data Science, Università Federico II di Napoli, 110/110 (2023)", "Italiano (C2)", "Inglese C1"):
        assert useful in out, f"{useful!r} manca in:\n{out}"


@pytest.mark.parametrize("text", [
    "Piazza Garibaldi, n. 3", "Viale della Libertà 12/B", "Corso Umberto I, 22", "V.le Europa 8", "Via Roma",
    "nato il 3 marzo 1985", "Data di nascita: 03-02-1985", "12/11/1985", "Età: 34 anni", "Ho 34 anni", "34enne",
    "081 555 1234", "(081) 5551234", "3331234567", "+44 20 7946 0958", "Nazionalità: Marocchina", "Stato civile: nubile",
    "Residente a Pollena Trocchia", "RSSMRA85T10A562S", "linkedin.com/in/tizia", "ESPOSITO SARA", "Esposito",
    "+39\n347 112 2334", "+39 347 112\n2334",
])
def test_personal_fragments(text):
    out = anon(f"Profilo\n{text}\nFine")
    assert "[" in out and text not in out and "2334" not in out, out


@pytest.mark.parametrize("text", [
    "Corso Python 40 ore", "Corso Excel 2023", "10 anni di esperienza", "fatturato da 50.000.000 di euro", "300.000.000 righe",
    "gestiti 12000 ordini", "dal 01/02/2010 al 31/12/2015", "Attestato del 15/07/2021", "2018-2020 Sviluppatore Java",
    "Docker, Kubernetes, React", "calcolo con matrice di covarianza", "gestione della commessa", "Politecnico di Milano, 105/110",
    "Tedesco B2", "Marina Militare", "Machine Learning, Azure DevOps", "ISO 27001", "Partita IVA", "via email e telefono",
    "voto 98\n2020 Stage",
])
def test_useful_fragments_are_untouched(text):
    assert anon(f"Profilo\n{text}\nFine") == f"Profilo\n{text}\nFine"


def test_gender_is_neutral_for_everyone():
    her = anon("Laureata in Economia, impiegata e coordinatrice. Infermiera.")
    him = anon("Laureato in Economia, impiegato e coordinatore. Infermiere.")
    assert her == him == "Laureato/a in Economia, impiegato/a e coordinatore. Infermiere/a."


def test_other_people_are_hidden():
    assert "Bianchi" not in anon("Referenze: il responsabile Marco Bianchi conferma quanto scritto.")


def test_required_terms_are_never_hidden():
    assert anon("Sede di lavoro: Milano", keep=("Milano",)) == "Sede di lavoro: Milano"


def test_gemini_findings_are_filtered(monkeypatch):
    """Si oscura solo cio' che serve: mai competenze dell'annuncio, atenei o pezzi di parole."""
    def fake(system, prompt, schema):
        return schema(findings=[{"text": t, "type": k} for t, k in [
            ("Ana", "PERSON"), ("Python", "OTHER"), ("Università di Salerno", "ADDRESS"), ("madre di due figli", "GENDER"),
            ("testo inventato", "OTHER"), ("Sarno", "ADDRESS"), ("Excel", "SKILL")]])

    monkeypatch.setattr(registry, "use_fakes", lambda: False)
    monkeypatch.setattr(gemini_client, "generate_json", fake)
    out = anon("Analisi dati con Python ed Excel, Università di Salerno. Vivo a Sarno, madre di due figli.")
    assert out == "Analisi dati con Python ed Excel, Università di Salerno. Vivo a [ADDRESS], [GENDER]."
