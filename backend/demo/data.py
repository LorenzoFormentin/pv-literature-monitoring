"""The invented articles, screening answers and cases of the demo (T33, ADR 0033).

Everything is made up: no real patient, author, journal, DOI or address. Journals and authors carry
"Demo" or a placeholder word, addresses end in `.invalid` (reserved, RFC 2606) and DOIs use the
prefix 10.0000, which no registry assigns. Only the active substances registered by seed.sh appear.
"""

from dataclasses import dataclass, field

SOURCE = {
    "name": "Demo literature archive (invented data)",
    "url": "https://archive.demo.invalid/",
    "source_type": "journal",
    "access_type": "open_access",
    "active": False,  # never consulted by a real search: only this script fills it
}
BASE = "https://archive.demo.invalid/articles/"
PRODUCTS = ("amiodarone", "sotalol", "prednisone")

# (days before today, trigger). Day zero of a case is the day its article was discovered, and the
# priority is computed on read from its age (ADR 0027): 14, 6 and 0 days give high, medium and low.
# The last run is "scheduled" so the scheduler of the demo stack does not start another one for a
# week (app/search_runs.py: scheduled_run_due).
RUNS = ((14, "manual"), (6, "manual"), (0, "scheduled"))

# A value "@-N" for event_onset is the day N days before the discovery of the article (ISO date).
type Value = tuple[str, int | None]  # (value, number of the text block it rests on; None: derived)


@dataclass(frozen=True)
class DemoCase:
    key: str
    values: dict[str, Value]


@dataclass(frozen=True)
class DemoArticle:
    key: str
    run: int  # index in RUNS
    title: str
    authors: list[str]
    journal: str
    doi: str
    abstract: str
    blocks: list[str]
    # Screening answer; "fail" = the service does not answer; None = no product named, so the
    # keyword pre-filter discards it and the model is never asked.
    screening: dict | str | None
    cases: list[DemoCase] = field(default_factory=list)


def _screen(decision: str, reason: str, *blocks: int) -> dict:
    return {
        "decision": decision,
        "reason": reason,
        "excluded_by": [],
        "passages": [{"block_index": block} for block in blocks],
    }


JOURNAL_IT = "Rivista Demo di Medicina Interna"
JOURNAL_EN = "Demo Journal of Clinical Pharmacology"
BULLETIN = "Demo Bulletin of Drug Safety"

QT_CASE = {
    "patient_age": ("78 years", 0),
    "patient_sex": ("male", 0),
    "active_substance": ("amiodarone", 0),
    "route": ("oral", 0),
    "dose": ("200 mg", 0),
    "frequency": ("once daily", 0),
    "indication": ("atrial fibrillation", 0),
    "reported_term": ("QT interval prolonged", 1),
    "meddra_preferred_term": ("Electrocardiogram QT prolonged", None),
    "event_onset": ("@-21", 1),
    "event_outcome": ("recovered", 2),
    "seriousness": ("other_serious", None),
    "seriousness_criterion": ("hospitalisation", None),
}

ARTICLES = [
    DemoArticle(
        key="qt_it",
        run=0,
        title="Prolungamento dell'intervallo QT in corso di terapia con amiodarone: "
        "descrizione di un caso",
        authors=["Esempio A.", "Fittizio B."],
        journal=JOURNAL_IT,
        doi="10.0000/lm-demo.001",
        abstract="Descriviamo un caso inventato di prolungamento del QT durante terapia con "
        "amiodarone, risolto dopo la sospensione del farmaco.",
        blocks=[
            "Riportiamo il caso di un uomo di 78 anni in terapia con amiodarone per via orale, "
            "200 mg una volta al giorno, per fibrillazione atriale.",
            "Dopo circa tre settimane di trattamento l'elettrocardiogramma ha mostrato un "
            "prolungamento dell'intervallo QT (QTc 540 ms); il paziente e' stato ricoverato per "
            "monitoraggio.",
            "L'amiodarone e' stato sospeso e il QTc e' tornato nei limiti in cinque giorni. Il "
            "caso e' stato descritto dal cardiologo curante.",
        ],
        screening=_screen("relevant", "One patient with a QT prolongation on amiodarone.", 0, 1),
        cases=[
            DemoCase(
                "A",
                {**QT_CASE, "duration": ("about 3 weeks", 1), "reporter": ("physician", 2)},
            )
        ],
    ),
    DemoArticle(
        key="thyroid",
        run=0,
        title="Thyroid dysfunction during amiodarone treatment: two case reports",
        authors=["Sample C.", "Placeholder D.", "Demo E."],
        journal=JOURNAL_EN,
        doi="10.0000/lm-demo.002",
        abstract="Two invented patients developed thyroid dysfunction while taking amiodarone.",
        blocks=[
            "Case 1: a 64-year-old woman treated with oral amiodarone 200 mg daily for paroxysmal "
            "atrial fibrillation developed fatigue and weight gain after six months.",
            "Laboratory tests showed hypothyroidism (TSH 18 mIU/L). Levothyroxine was started and "
            "the symptoms improved.",
            "Case 2: a 59-year-old man receiving amiodarone 400 mg daily developed palpitations "
            "and weight loss after eight months.",
            "Thyrotoxicosis was diagnosed and he was admitted to hospital; amiodarone was "
            "withdrawn and he recovered within two months.",
            "Both cases were reported by the treating endocrinologist.",
        ],
        screening=_screen("relevant", "Two patients with thyroid disorders on amiodarone.", 0, 2),
        cases=[
            DemoCase(
                "B1",
                {
                    "patient_age": ("64 years", 0),
                    "patient_sex": ("female", 0),
                    "active_substance": ("amiodarone", 0),
                    "route": ("oral", 0),
                    "dose": ("100 mg", 0),  # a deliberate slip: the operator corrects it
                    "frequency": ("daily", 0),
                    "indication": ("paroxysmal atrial fibrillation", 0),
                    "duration": ("6 months", 0),
                    "reported_term": ("hypothyroidism", 1),
                    "meddra_preferred_term": ("Hypothyroidism", None),
                    "event_onset": ("@-40", 0),
                    "event_outcome": ("recovered", 1),
                    "seriousness": ("not_serious", None),
                    "reporter": ("physician", 4),
                },
            ),
            DemoCase(
                "B2",
                {
                    "patient_age": ("59 years", 2),
                    "patient_sex": ("male", 2),
                    "active_substance": ("amiodarone", 2),
                    "dose": ("400 mg", 2),
                    "frequency": ("daily", 2),
                    "duration": ("8 months", 2),
                    "reported_term": ("thyrotoxicosis", 3),
                    "meddra_preferred_term": ("Hyperthyroidism", None),
                    "event_outcome": ("recovered", 3),
                    "seriousness": ("other_serious", None),
                    "seriousness_criterion": ("hospitalisation", None),
                    "reporter": ("physician", 4),
                },
            ),
        ],
    ),
    DemoArticle(
        key="survey",
        run=0,
        title="Aderenza alla terapia anticoagulante orale negli anziani: indagine ambulatoriale",
        authors=["Fittizio B."],
        journal=JOURNAL_IT,
        doi="10.0000/lm-demo.003",
        abstract="Indagine inventata sull'aderenza alla terapia in un ambulatorio.",
        blocks=[
            "Abbiamo intervistato 120 pazienti seguiti in un ambulatorio inventato sulla "
            "regolarita' dell'assunzione della terapia anticoagulante.",
            "L'aderenza dichiarata e' stata buona nella maggior parte dei casi.",
        ],
        screening=None,
    ),
    DemoArticle(
        key="review",
        run=0,
        title="Sotalol and torsades de pointes: a narrative review of published reports",
        authors=["Demo E.", "Sample C."],
        journal=JOURNAL_EN,
        doi="10.0000/lm-demo.004",
        abstract="An invented narrative review of the arrhythmic risk of sotalol.",
        blocks=[
            "This review summarises the general literature on sotalol and the risk of torsades "
            "de pointes.",
            "No individual patient is described; the review discusses mechanisms and monitoring.",
        ],
        screening=_screen("not_relevant", "A review without any individual patient.", 1),
    ),
    DemoArticle(
        key="glucose",
        run=1,
        title="Hyperglycaemia during prednisone therapy in a patient without diabetes",
        authors=["Placeholder D."],
        journal=BULLETIN,
        doi="10.0000/lm-demo.005",
        abstract="An invented patient developed hyperglycaemia while taking prednisone.",
        blocks=[
            "A 52-year-old woman received prednisone 25 mg daily by mouth for a flare of a "
            "rheumatic disease.",
            "On day 10 her fasting glucose was 13 mmol/L and she was admitted for insulin "
            "titration.",
            "Glucose returned to normal after tapering prednisone. Reported by the hospital "
            "pharmacist.",
        ],
        screening=_screen("relevant", "One patient with hyperglycaemia on prednisone.", 0, 1),
        cases=[
            DemoCase(
                "C",
                {
                    "patient_age": ("52 years", 0),
                    "patient_sex": ("female", 0),
                    "active_substance": ("prednisone", 0),
                    "route": ("oral", 0),
                    "dose": ("25 mg", 0),
                    "frequency": ("daily", 0),
                    "indication": ("rheumatic disease flare", 0),
                    "duration": ("10 days", 1),
                    "reported_term": ("hyperglycaemia", 1),
                    "meddra_preferred_term": ("Hyperglycaemia", None),
                    "event_outcome": ("recovered", 2),
                    "seriousness": ("other_serious", None),
                    "seriousness_criterion": ("hospitalisation", None),
                    "reporter": ("pharmacist", 2),
                },
            )
        ],
    ),
    DemoArticle(
        key="notice",
        run=1,
        title="Nota informativa: aggiornamento delle avvertenze per i medicinali con sotalol",
        authors=["Redazione Demo"],
        journal=BULLETIN,
        doi="10.0000/lm-demo.006",
        abstract="Avviso inventato su nuove avvertenze di sicurezza.",
        blocks=[
            "Le informazioni sul prodotto dei medicinali con sotalol sono state aggiornate "
            "con nuove avvertenze sul controllo dell'elettrocardiogramma.",
            "L'avviso non descrive alcun paziente.",
        ],
        screening=_screen(
            "safety_information", "A safety notice on sotalol, not a patient case.", 0
        ),
    ),
    DemoArticle(
        key="qt_en",
        run=1,
        # Same DOI as "qt_it": the archive lists the English version of the same paper.
        title="QT interval prolongation during amiodarone therapy: English version of a case "
        "description",
        authors=["Esempio A.", "Fittizio B."],
        journal=JOURNAL_EN,
        doi="10.0000/lm-demo.001",
        abstract="English version of an invented case of QT prolongation on amiodarone.",
        blocks=[
            "We report a 78-year-old man taking oral amiodarone 200 mg once daily for atrial "
            "fibrillation.",
            "After about three weeks the electrocardiogram showed a prolonged QT interval (QTc "
            "540 ms) and he was admitted for monitoring.",
            "Amiodarone was stopped and the QTc returned to normal within five days.",
        ],
        screening=_screen("relevant", "One patient with a QT prolongation on amiodarone.", 0, 1),
        cases=[DemoCase("D", dict(QT_CASE))],
    ),
    DemoArticle(
        key="letter",
        run=2,
        # Same title as "glucose", another DOI: a letter on that paper.
        title="Hyperglycaemia during prednisone therapy in a patient without diabetes",
        authors=["Sample C."],
        journal=JOURNAL_EN,
        doi="10.0000/lm-demo.008",
        abstract="An invented letter commenting on a case of hyperglycaemia on prednisone.",
        blocks=[
            "Letter: comments on the management of steroid-induced hyperglycaemia with "
            "prednisone in hospital wards.",
        ],
        screening=_screen("not_relevant", "A letter without any individual patient.", 0),
    ),
    DemoArticle(
        key="overdose",
        run=2,
        title="Sotalol overdose with bradycardia and hypotension: a case report",
        authors=["Demo E."],
        journal=JOURNAL_EN,
        doi="10.0000/lm-demo.009",
        abstract="An invented accidental overdose of sotalol tablets.",
        blocks=[
            "A patient of unstated age took about 1.6 g of sotalol tablets by mistake.",
            "Severe bradycardia and hypotension required intensive care and temporary pacing.",
            "The patient survived without sequelae. Reported by the intensive care team.",
        ],
        screening=_screen("relevant", "One patient with a sotalol overdose.", 0, 1),
        cases=[
            DemoCase(
                "E",
                {
                    "active_substance": ("sotalol", 0),
                    "route": ("oral", 0),
                    "dose": ("about 1.6 g, single dose", 0),
                    "reported_term": ("bradycardia", 1),
                    "meddra_preferred_term": ("Bradycardia", None),
                    "event_outcome": ("recovered", 2),
                    "seriousness": ("fatal_life_threatening", None),
                    "seriousness_criterion": ("life-threatening", None),
                    "reporter": ("physician", 2),
                },
            )
        ],
    ),
    DemoArticle(
        key="skin",
        run=2,
        title="Reazioni cutanee durante terapia con prednisone: due casi",
        authors=["Esempio A."],
        journal=JOURNAL_IT,
        doi="10.0000/lm-demo.010",
        abstract="Due casi inventati di reazioni cutanee durante terapia corticosteroidea.",
        blocks=[
            "Caso 1: donna di 45 anni in terapia con prednisone 10 mg al giorno per via orale per "
            "asma; dopo due settimane ha presentato acne al volto.",
            "L'acne e' migliorata con terapia topica senza sospendere il farmaco.",
            "Caso 2: paziente di sesso femminile con eruzione cutanea pruriginosa durante una "
            "terapia corticosteroidea non specificata; dati clinici incompleti.",
        ],
        screening=_screen("relevant", "Skin reactions in two patients on prednisone.", 0, 2),
        cases=[
            DemoCase(
                "F",
                {
                    "patient_age": ("45 years", 0),
                    "active_substance": ("prednisone", 0),
                    "route": ("oral", 0),
                    "dose": ("10 mg", 0),
                    "frequency": ("daily", 0),
                    "indication": ("asthma", 0),
                    "duration": ("2 weeks", 0),
                    "reported_term": ("acne", 0),
                    "meddra_preferred_term": ("Acne", None),
                    "event_outcome": ("recovering", 1),
                    "seriousness": ("not_serious", None),
                },
            ),
            DemoCase(
                "G",
                {
                    "patient_sex": ("female", 2),
                    "reported_term": ("pruritic rash", 2),
                    "meddra_preferred_term": ("Rash pruritic", None),
                    "seriousness": ("not_serious", None),
                },
            ),
        ],
    ),
]

# What the operator does, through the API, after the searches (case keys as above).
DRAFTS = {
    # Corrections with a passage, and a field marked unknown.
    "B1": {
        "fields": {
            "dose": {"state": "set", "value": "200 mg", "passage_blocks": [0]},
            "event_outcome": {"state": "set", "value": "recovering", "passage_blocks": [1]},
            "reporter_country": {"state": "unknown"},
        },
        "reason": "Demo: dose and outcome checked against the article.",
    },
    # The event of case 2 is too vague: the operator marks it unknown, so this case and case E
    # have no field filled in both and their percentage is invented (CASE_PAIRS).
    "G": {
        "fields": {
            key: {"state": "unknown"}
            for key in ("reported_term", "meddra_preferred_term", "seriousness")
        },
        "reason": "Demo: the article does not describe the event of case 2 clearly enough.",
    },
}
REJECTED = {"C": "Demo: the event is already known from an earlier internal report."}
APPROVED = {"B2": "Demo: fields checked against the article; the case is complete."}

# Case pairs written as T22 evidence (case_dedup.persist), with the T32 field similarity computed
# by agent/case_similarity.py on the local embeddings. "invented": a made-up value, where the
# calculation has nothing to give, so that every pair of the demo shows a percentage (requester).
# decision: None = left for the operator in the video.
CASE_PAIRS = [
    {"origin": "D", "peer": "A", "invented": None, "decision": None},  # same patient: high value
    {"origin": "F", "peer": "B1", "invented": None, "decision": "dismissed"},  # different: low
    {"origin": "G", "peer": "E", "invented": 0.58, "decision": None},
    {"origin": "E", "peer": "B2", "invented": 0.74, "decision": None},
]
# Made-up semantic score of the article pairs, which the exact checks alone do not give.
ARTICLE_SIMILARITY = {("qt_it", "qt_en"): 0.96, ("glucose", "letter"): 0.41}
# Article pairs come from the exact checks of the graph itself (same DOI, same title).
ARTICLE_DECISIONS = {("glucose", "letter"): "dismissed"}  # ("qt_it", "qt_en") stays open
