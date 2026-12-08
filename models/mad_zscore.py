"""
MAD-Score (Median Absolute Deviation)

Robust gegen Ausreißer: Median statt Mittelwert, MAD statt Standardabweichung.
Bleibt stabil, solange weniger als ca. 50% der Werte Ausreißer sind.

Bewusst OHNE Faktor 1.4826 (wie im AbSys-Plugin):
MAD-Score und Z-Score haben dadurch verschiedene Skalen und eigene Schwellen.
Faustregel: MAD-Score 3.0 entspricht ungefähr Z-Score 2.0
"""

import numpy as np
from typing import List, Dict

DEFAULT_THRESHOLD_MAD = 3.0


def mad_zscore(
        verbrauch_liste: List[float],
        threshold: float = DEFAULT_THRESHOLD_MAD
) -> Dict:
    """
    Prüft ALLE Werte gegen Median und MAD der Reihe.

    Beispiel:
        verbrauch = [100, 105, 98, 102, 99, 250]

        1. Median:                        100.5
        2. Abweichungen vom Median:       [0.5, 4.5, 2.5, 1.5, 1.5, 149.5]
        3. MAD (Median der Abweichungen): 2.0
        4. Score für 250: (250 - 100.5) / 2.0 = 74.75
        5. Bei threshold=3.0: ANOMALIE

    Returns:
        {
            'median': float,
            'mad_std': float,          # der MAD (Name passend zu utils/visualization.py)
            'z_score': list,           # Score je Wert
            'anomalien': list,         # True/False je Wert
            'anomalien_indizes': list,
            'methode': str,
            'threshold': float
        }
    """
    werte = np.array(verbrauch_liste, dtype=float)

    median = np.median(werte)
    mad = np.median(np.abs(werte - median))

    if mad == 0:
        # mehr als die Hälfte der Werte ist identisch -> jede Abweichung davon ist auffällig
        z_score = np.where(werte == median, 0.0, np.where(werte > median, np.inf, -np.inf))
    else:
        z_score = (werte - median) / mad

    anomalien = (np.abs(z_score) > threshold).tolist()

    return {
        'median': float(median),
        'mad_std': float(mad),
        'z_score': z_score.tolist(),
        'anomalien': anomalien,
        'anomalien_indizes': [i for i, a in enumerate(anomalien) if a],
        'methode': 'MAD',
        'threshold': float(threshold)
    }
