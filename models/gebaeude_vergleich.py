"""
Gebäude-Vergleich (vertikale Prüfung / Querschnitt)

Horizontal (loo_zscore.py):  Mieter vs. seine EIGENE Historie
Vertikal   (diese Datei):    Mieter vs. die ANDEREN Mieter im selben Gebäude, im selben Monat

Idee: Alle Mieter eines Gebäudes erleben dasselbe Wetter im selben Monat.
Weicht einer stark vom Rest des Hauses ab, ist das verdächtig - auch wenn
der Wert in seine eigene Historie noch passt (z.B. Zähler langsam defekt).

Methode: Leave-One-Out + Median/MAD
- Der geprüfte Mieter wird aus der Vergleichsgruppe ausgeschlossen (wie bei LOO)
- Median statt Mittelwert, weil Gebäude oft nur 4-10 Mieter haben
  und ein einzelner Ausreißer den Mittelwert sofort verzieht
- MAD bewusst OHNE Faktor 1.4826 (gleiche Entscheidung wie im restlichen Projekt)
"""

import numpy as np
import pandas as pd
from typing import List, Dict

# ============================================================
# KONFIGURATION
# ============================================================
DEFAULT_THRESHOLD_GEBAEUDE = 3.0   # ab welchem |Score| gilt der Mieter als auffällig
MIN_NACHBARN = 2                   # weniger Vergleichsmieter -> keine Aussage möglich
                                   # (2 = ab 3 Wohnungen prüfbar; statistisch belastbar erst ab ca. 4-5 Nachbarn)
MIN_MEDIAN_NACHBARN = 1.0          # Gebäude-Median darunter (z.B. Heizung im Sommer) -> nicht prüfen

# Spaltennamen im DataFrame (anpassen, falls die CSV anders heißt)
SPALTE_GEBAEUDE = 'Gebaeude'
SPALTE_MIETER = 'Mieter'
SPALTE_TYP = 'Typ'
SPALTE_MONAT = 'Monat'
SPALTE_VERBRAUCH = 'Verbrauch'


def gebaeude_vergleich(
        verbrauch_mieter: float,
        verbrauch_nachbarn: List[float],
        threshold: float = DEFAULT_THRESHOLD_GEBAEUDE,
        min_nachbarn: int = MIN_NACHBARN
) -> Dict:
    """
    Vergleicht EINEN Mieter mit den anderen Mietern im selben Gebäude (ein Monat, ein Gerätetyp).

    Beispiel:
        verbrauch_mieter   = 310
        verbrauch_nachbarn = [95, 110, 102, 120, 98]

        1. Median der Nachbarn:            102
        2. Abweichungen vom Median:        [7, 8, 0, 18, 4]
        3. MAD (Median der Abweichungen):  7
        4. Score: (310 - 102) / 7 = 29.7
        5. Bei threshold=3.0: AUFFÄLLIG (29.7 > 3.0)
        6. Verhältnis: 310 / 102 = 3.04 -> Mieter verbraucht 3x so viel wie das Haus

    Args:
        verbrauch_mieter: Monatsverbrauch des geprüften Mieters
        verbrauch_nachbarn: Monatsverbräuche der anderen Mieter (OHNE den geprüften)
        threshold: Ab welchem |Score| gilt der Mieter als auffällig
        min_nachbarn: Mindestanzahl Vergleichsmieter, sonst 'nicht prüfbar'

    Returns:
        {
            'median_nachbarn': float,
            'mad_nachbarn': float,
            'score': float,              # robuster Abstand zum Gebäude-Median
            'verhaeltnis': float,        # Mieter / Gebäude-Median (1.0 = genau wie das Haus)
            'ist_anomalie': bool,
            'pruefbar': bool,            # False wenn zu wenig Nachbarn oder Median ~ 0
            'grund': str,                # Erklärung, falls nicht prüfbar
            'anzahl_nachbarn': int,
            'methode': str,
            'threshold': float
        }
    """
    nachbarn = np.array(verbrauch_nachbarn, dtype=float)

    ergebnis = {
        'median_nachbarn': np.nan,
        'mad_nachbarn': np.nan,
        'score': np.nan,
        'verhaeltnis': np.nan,
        'ist_anomalie': False,
        'pruefbar': True,
        'grund': '',
        'anzahl_nachbarn': len(nachbarn),
        'methode': 'Gebäude-Vergleich (LOO Median/MAD)',
        'threshold': float(threshold)
    }

    # Prüfung 1: genug Vergleichsmieter?
    if len(nachbarn) < min_nachbarn:
        ergebnis['pruefbar'] = False
        ergebnis['grund'] = f"Nur {len(nachbarn)} Nachbarn (min. {min_nachbarn})"
        return ergebnis

    median = np.median(nachbarn)
    mad = np.median(np.abs(nachbarn - median))

    ergebnis['median_nachbarn'] = float(median)
    ergebnis['mad_nachbarn'] = float(mad)

    # Prüfung 2: verbraucht das Haus überhaupt etwas? (Heizung im Sommer -> alles ~0)
    if median < MIN_MEDIAN_NACHBARN:
        ergebnis['pruefbar'] = False
        ergebnis['grund'] = f"Gebäude-Median {median:.2f} zu klein (z.B. Sommer)"
        return ergebnis

    ergebnis['verhaeltnis'] = float(verbrauch_mieter / median)

    # Score berechnen
    if mad == 0:
        # alle Nachbarn (fast) identisch -> jede Abweichung ist auffällig
        if verbrauch_mieter == median:
            score = 0.0
        else:
            score = np.inf if verbrauch_mieter > median else -np.inf
    else:
        score = (verbrauch_mieter - median) / mad

    ergebnis['score'] = float(score)
    ergebnis['ist_anomalie'] = bool(abs(score) > threshold)

    return ergebnis


def pruefe_gebaeude_monat(
        df: pd.DataFrame,
        gebaeude: str,
        typ,
        monat,
        threshold: float = DEFAULT_THRESHOLD_GEBAEUDE,
        min_nachbarn: int = MIN_NACHBARN
) -> pd.DataFrame:
    """
    Prüft ALLE Mieter eines Gebäudes für einen Monat und einen Gerätetyp.

    Erwartet monatliche Verbräuche (bereits auf volle Monate interpoliert).
    Hat ein Mieter mehrere Geräte desselben Typs (z.B. 5 EHKV), werden sie summiert.

    Args:
        df: DataFrame mit den Spalten aus der KONFIGURATION oben
        gebaeude: Gebäude-ID
        typ: Gerätetyp (z.B. 100 für EHKV) - nur gleiche Typen sind vergleichbar
        monat: Monat (gleiches Format wie in der Spalte SPALTE_MONAT)
        threshold: Score-Schwelle

    Returns:
        DataFrame mit einer Zeile pro Mieter und dem Prüfergebnis
    """
    # Filter: nur dieses Gebäude, dieser Typ, dieser Monat
    maske = (
        (df[SPALTE_GEBAEUDE] == gebaeude) &
        (df[SPALTE_TYP] == typ) &
        (df[SPALTE_MONAT] == monat)
    )

    # Summe pro Mieter (mehrere Geräte in einer Wohnung -> ein Wert)
    pro_mieter = df[maske].groupby(SPALTE_MIETER)[SPALTE_VERBRAUCH].sum()

    zeilen = []
    for mieter, verbrauch in pro_mieter.items():
        nachbarn = pro_mieter.drop(mieter).tolist()        # Leave-One-Out
        ergebnis = gebaeude_vergleich(verbrauch, nachbarn, threshold, min_nachbarn)
        ergebnis[SPALTE_MIETER] = mieter
        ergebnis[SPALTE_VERBRAUCH] = float(verbrauch)
        zeilen.append(ergebnis)

    spalten = [SPALTE_MIETER, SPALTE_VERBRAUCH, 'median_nachbarn', 'verhaeltnis',
               'score', 'ist_anomalie', 'pruefbar', 'grund', 'anzahl_nachbarn']
    return pd.DataFrame(zeilen)[spalten] if zeilen else pd.DataFrame(columns=spalten)
