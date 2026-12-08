"""
Gebäude-Vergleich: horizontale + vertikale Prüfung kombiniert (Backoffice)

Für JEDEN Monatswert einer Wohnung zwei Fragen:

1. Horizontal: Passt der Wert zur eigenen Historie der Wohnung?
   -> Methode frei wählbar: Z-Score, MAD oder LOO Z-Score
      (LOO hier für JEDEN Monat: der geprüfte Monat wird aus der Historie herausgenommen)

2. Vertikal: Passt der Wert zu den anderen Wohnungen im selben Monat?
   -> immer LOO Z-Score: Familie Müller wird gegen den Durchschnitt der ANDEREN geprüft,
      damit ein Ausreißer den Hausdurchschnitt nicht selbst nach oben zieht
   -> VERTIKAL_RELATIV = True: verglichen wird nicht der absolute Verbrauch, sondern
      "Verbrauch / eigenes Normalniveau" (Median der übrigen eigenen Monate).
      Grund: Eine große Wohnung (immer +25%) wäre sonst in jedem kalten Monat auffällig.

      Beispiel kalter Dezember, ganzes Haus +80%:
          Schmidt: 232 kWh / normal 129 = 1.80
          andere:  1.78, 1.81, 1.79 ...      -> passt zum Haus -> nur Hinweis
      Beispiel September, nur Müller:
          Müller:  310 kWh / normal 101 = 3.07
          andere:  1.00, 0.98, 1.02 ...      -> passt NICHT zum Haus -> Anomalie

Leerstand (Verbrauch <= LEERSTAND_GRENZE) zählt NICHT zum Hausdurchschnitt
und NICHT zur eigenen Historie - sonst ziehen leere Wohnungen alles nach unten.

Entscheidung:
    horizontal auffällig + vertikal auffällig (gleiche Richtung)  -> 🔴 Anomalie
    horizontal auffällig + vertikal normal                         -> 🟡 Hinweis: ganzes Haus verändert
    horizontal auffällig + vertikal nicht prüfbar                  -> 🟠 Anomalie (ohne Hausabgleich)
    horizontal normal    + vertikal auffällig                      -> 🔵 Info: weicht vom Haus ab
    horizontal normal    + vertikal normal                         -> ✅ ok
"""

import numpy as np
import pandas as pd
from typing import List, Tuple

from models.classic_zscore import classic_zscore
from models.mad_zscore import mad_zscore
from models.loo_zscore import loo_zscore

# ============================================================
# KONFIGURATION
# ============================================================
DEFAULT_THRESHOLD_HAUS = 2.0        # LOO Z-Score Schwelle für den Hausvergleich
MIN_NACHBARN = 2                    # mind. 2 andere BEWOHNTE Wohnungen im Monat (Std braucht 2 Werte)
LEERSTAND_GRENZE = 0.0              # Monatsverbrauch <= diesem Wert gilt als Leerstand
MIN_HISTORIE = 5                    # mind. so viele bewohnte Monate für die horizontale Prüfung
MIN_ABWEICHUNG_HAUS = 0.20          # zusätzlich mind. 20% Abweichung vom Haus nötig
                                    # (sonst wird bei sehr einheitlichem Haus schon +4% auffällig)
VERTIKAL_RELATIV = True             # True = Veränderung vergleichen (fair für große Wohnungen)
                                    # False = absoluten Verbrauch vergleichen

STATUS_LEER = "⚫ Leerstand?"
STATUS_ZU_WENIG = "⚪ zu wenig Historie"
STATUS_OK = "✅ ok"
STATUS_INFO = "🔵 Info: weicht vom Haus ab"
STATUS_HINWEIS = "🟡 Hinweis: ganzes Haus verändert"
STATUS_OHNE_HAUS = "🟠 Anomalie (ohne Hausabgleich)"
STATUS_ANOMALIE = "🔴 Anomalie"


def horizontal_pro_monat(werte: List[float], methode: str, threshold: float) -> Tuple[list, list]:
    """
    Horizontale Prüfung: Score und Anomalie-Flag für JEDEN Wert einer Wohnung.

    Args:
        werte: Monatsverbräuche einer Wohnung (chronologisch, ohne Leerstand)
        methode: "classic", "mad" oder "loo"
        threshold: Schwelle der gewählten Methode

    Returns:
        (z_liste, anomalie_liste) - je ein Eintrag pro Monat
    """
    if methode == "loo":
        z_liste, anomalie_liste = [], []
        for i in range(len(werte)):
            andere = werte[:i] + werte[i + 1:]               # Monat i herausnehmen
            e = loo_zscore(andere + [werte[i]], threshold)   # loo_zscore prüft den LETZTEN Wert
            z_liste.append(e['z_score'])
            anomalie_liste.append(e['ist_anomalie'])
        return z_liste, anomalie_liste

    if methode == "mad":
        e = mad_zscore(werte, threshold)
        return e['z_score'], e['anomalien']

    if methode == "classic":
        e = classic_zscore(werte, threshold)
        if e is None:                                       # classic_zscore gibt bei Std = 0 nichts zurück
            return [0.0] * len(werte), [False] * len(werte)
        return list(e['z_score']), list(e['anomalien'])

    raise ValueError(f"Unbekannte Methode: {methode}")


def haus_vergleich(verbrauch: float, nachbarn: List[float], threshold: float) -> dict:
    """
    Vertikale Prüfung: EINE Wohnung gegen die anderen bewohnten Wohnungen im selben Monat.

    Beispiel mit absoluten Werten (Familie Müller = 300, Nachbarn = [100, 120, 90, 110, 105]):
        Mittelwert OHNE Müller:  105
        Std OHNE Müller:         11.2
        Z = (300 - 105) / 11.2 = 17.4  -> auffällig

        Mit Müller im Durchschnitt wären es 137.5 - der Ausreißer würde sich selbst "verstecken".
    """
    if len(nachbarn) < MIN_NACHBARN:
        return {'pruefbar': False, 'z': np.nan, 'ist_anomalie': False, 'haus_mittel': np.nan}

    e = loo_zscore(list(nachbarn) + [verbrauch], threshold)

    # Z-Score allein reicht nicht: bei fast gleichen Nachbarn ist die Std winzig
    # -> zusätzlich muss die Abweichung vom Hausmittel spürbar sein
    mittel = e['mittelwert']
    abweichung = abs(verbrauch - mittel) / mittel if mittel > 0 else np.inf
    ist_anomalie = e['ist_anomalie'] and abweichung >= MIN_ABWEICHUNG_HAUS

    return {'pruefbar': True, 'z': e['z_score'], 'ist_anomalie': ist_anomalie,
            'haus_mittel': mittel}


def entscheide(leer, h_pruefbar, h_anomalie, h_z, v_pruefbar, v_anomalie, v_z) -> str:
    """ Kombiniert horizontal + vertikal zu einem Status (siehe Tabelle oben) """
    if leer:
        return STATUS_LEER
    if not h_pruefbar:
        return STATUS_ZU_WENIG
    if not h_anomalie:
        return STATUS_INFO if (v_pruefbar and v_anomalie) else STATUS_OK
    if not v_pruefbar:
        return STATUS_OHNE_HAUS
    # Anomalie nur, wenn beide in DIESELBE Richtung zeigen (beide zu hoch oder beide zu niedrig)
    if v_anomalie and np.sign(h_z) == np.sign(v_z):
        return STATUS_ANOMALIE
    return STATUS_HINWEIS


def pruefe_gebaeude(
        df: pd.DataFrame,
        methode: str,
        threshold_horizontal: float,
        threshold_haus: float = DEFAULT_THRESHOLD_HAUS
) -> pd.DataFrame:
    """
    Prüft alle Monatswerte aller Wohnungen eines Gebäudes.

    Args:
        df: Spalten 'Wohnung', 'Monat' (z.B. "2024-03"), 'Verbrauch'
        methode: horizontale Methode ("classic", "mad", "loo")
        threshold_horizontal: Schwelle der horizontalen Methode
        threshold_haus: LOO-Schwelle für den Hausvergleich

    Returns:
        DataFrame: Wohnung | Monat | Verbrauch | Haus_Mittel | Z_horizontal | Z_Haus | Status
    """
    # ein Wert pro Wohnung und Monat (mehrere Ablesungen im Monat -> Summe)
    df = df.groupby(['Wohnung', 'Monat'], as_index=False)['Verbrauch'].sum()
    df = df.sort_values(['Wohnung', 'Monat']).reset_index(drop=True)
    df['leer'] = df['Verbrauch'] <= LEERSTAND_GRENZE

    df['Z_horizontal'] = np.nan
    df['h_anomalie'] = False
    df['h_pruefbar'] = False
    df['Z_Haus'] = np.nan
    df['v_anomalie'] = False
    df['v_pruefbar'] = False
    df['Haus_Mittel'] = np.nan

    # 1. horizontal: jede Wohnung gegen ihre eigenen bewohnten Monate
    bewohnt = df[~df['leer']]
    for wohnung, gruppe in bewohnt.groupby('Wohnung'):
        if len(gruppe) < MIN_HISTORIE:
            continue
        z, anomalie = horizontal_pro_monat(gruppe['Verbrauch'].tolist(), methode, threshold_horizontal)
        df.loc[gruppe.index, 'Z_horizontal'] = z
        df.loc[gruppe.index, 'h_anomalie'] = anomalie
        df.loc[gruppe.index, 'h_pruefbar'] = True

    # 2. vertikal: jede Wohnung gegen die ANDEREN bewohnten Wohnungen im selben Monat
    #    Vergleichswert = absoluter Verbrauch oder Verbrauch / eigenes Normalniveau
    bewohnt = df[~df['leer']].copy()
    if VERTIKAL_RELATIV:
        bewohnt['vergleichswert'] = np.nan
        for wohnung, gruppe in bewohnt.groupby('Wohnung'):
            for idx in gruppe.index:
                eigene_andere = gruppe.drop(idx)['Verbrauch']        # eigener Monat NICHT im Normalniveau
                if len(eigene_andere) >= 2:
                    bewohnt.loc[idx, 'vergleichswert'] = bewohnt.loc[idx, 'Verbrauch'] / eigene_andere.median()
    else:
        bewohnt['vergleichswert'] = bewohnt['Verbrauch']

    for monat, gruppe in bewohnt.groupby('Monat'):
        for idx, zeile in gruppe.iterrows():
            andere = gruppe.drop(idx)
            df.loc[idx, 'Haus_Mittel'] = andere['Verbrauch'].mean() if len(andere) else np.nan  # nur zur Anzeige
            if pd.isna(zeile['vergleichswert']):
                continue                                             # zu wenig eigene Monate
            nachbarn = andere['vergleichswert'].dropna().tolist()
            v = haus_vergleich(zeile['vergleichswert'], nachbarn, threshold_haus)
            df.loc[idx, 'Z_Haus'] = v['z']
            df.loc[idx, 'v_anomalie'] = v['ist_anomalie']
            df.loc[idx, 'v_pruefbar'] = v['pruefbar']

    # 3. Entscheidung je Monatswert
    df['Status'] = [
        entscheide(z['leer'], z['h_pruefbar'], z['h_anomalie'], z['Z_horizontal'],
                   z['v_pruefbar'], z['v_anomalie'], z['Z_Haus'])
        for _, z in df.iterrows()
    ]

    return df[['Wohnung', 'Monat', 'Verbrauch', 'Haus_Mittel', 'Z_horizontal', 'Z_Haus', 'Status']]
