"""
Gebäude-Ansicht: mehrere Wohnungen in Tabs + vertikaler Vergleich

Jeder Monatswert jeder Wohnung wird zweimal geprüft (Logik in models/gebaeude_vergleich.py):
    horizontal -> vs. eigene Historie (Methode aus der Sidebar: Z-Score, MAD, LOO)
    vertikal   -> vs. die anderen BEWOHNTEN Wohnungen im selben Monat (LOO Z-Score)
Anomalie nur, wenn beides zutrifft. Steigt das ganze Haus -> nur Hinweis.

Leere Tabs und Monate mit 0 Verbrauch gelten als Leerstand und zählen nicht zum Hausdurchschnitt.

ZURÜCKBAUEN:
    - schnell:     in app.py  GEBAEUDE_MODUS = False  setzen -> alte Einzelgeräte-Ansicht
    - komplett:    git checkout main  (alles liegt im Branch feature/gebaeude-vergleich)
"""

import streamlit as st
import pandas as pd

from models.gebaeude_vergleich import (
    pruefe_gebaeude,
    DEFAULT_THRESHOLD_HAUS,
    MIN_NACHBARN,
    STATUS_ANOMALIE,
    STATUS_OHNE_HAUS,
    STATUS_HINWEIS
)
from utils.data_processing import (
    berechne_verbrauch_aus_zaehlerstand,
    konvertiere_zu_dataframe
)


# ============================================================
# KONFIGURATION
# ============================================================
ANZAHL_WOHNUNGEN_DEFAULT = 3
MAX_WOHNUNGEN = 10
KEY_PREFIX = "geb_"                      # alle Eingabefelder dieser Ansicht beginnen damit (für Reset)
GERAETE_TYPEN = ['EHKV', 'WMZ', 'KWZ', 'WWZ', 'STR']
LEGENDE = """
| Symbol | Bedeutung |
|---|---|
| 🔴 | **Anomalie** - weicht von eigener Historie UND vom Haus ab |
| 🟠 | Anomalie ohne Hausabgleich - zu wenig bewohnte Nachbarn in dem Monat |
| 🟡 | Hinweis - auffällig, aber das ganze Haus hat sich ähnlich verändert |
| 🔵 | Info - für die Wohnung normal, aber anders als der Rest des Hauses |
| ✅ | ok |
| ⚪ | zu wenig eigene Monate für die horizontale Prüfung |
| ⚫ | 0-Verbrauch -> Leerstand? (zählt nicht zum Hausdurchschnitt) |
"""


def gebaeude_sidebar() -> dict:
    """ Zusätzliche Einstellungen für den Gebäude-Vergleich in der Sidebar """
    with st.sidebar:
        st.divider()
        st.subheader("Gebäude-Vergleich")

        anzahl_wohnungen = st.number_input(
            "Anzahl Wohnungen",
            min_value=2,
            max_value=MAX_WOHNUNGEN,
            value=ANZAHL_WOHNUNGEN_DEFAULT,
            step=1
        )

        threshold_haus = st.slider(
            "Schwelle Hausvergleich (LOO Z-Score)",
            min_value=1.5,
            max_value=4.0,
            value=DEFAULT_THRESHOLD_HAUS,
            step=0.1,
            help="Ab diesem |Z| weicht eine Wohnung auffällig vom Rest des Hauses ab"
        )

        st.caption(f"Hausvergleich ab {MIN_NACHBARN + 1} bewohnten Wohnungen im Monat. "
                   "Leerstand zählt nicht mit.")

    return {
        'anzahl_wohnungen': int(anzahl_wohnungen),
        'threshold_haus': threshold_haus
    }


def input_gebaeude_meta() -> dict:
    """ Gemeinsame Daten für das ganze Gebäude (gelten für alle Wohnungs-Tabs) """
    st.subheader("Gebäude")
    col1, col2 = st.columns(2)

    with col1:
        anlagen_nr = st.text_input("Anlagen-Nr / Gebäude:", placeholder="100-999999",
                                   key=f"{KEY_PREFIX}anlagen_nr")
    with col2:
        geraete_typ = st.selectbox("Typ (für alle Wohnungen gleich):", options=GERAETE_TYPEN,
                                   key=f"{KEY_PREFIX}typ")

    return {'anlagen_nr': anlagen_nr, 'geraete_typ': geraete_typ}


def input_wohnung(nr: int, anzahl_historie: int, modus: str) -> tuple:
    """
    Eingabetabelle für EINE Wohnung (gleicher Aufbau wie input_data() in app.py,
    aber mit eigenen Keys pro Wohnung, damit sich die Tabs nicht gegenseitig überschreiben).

    Returns:
        Tuple (geraete_nr, datum_liste, wert_liste, tausch_liste)
    """
    k = f"{KEY_PREFIX}w{nr}_"            # z.B. "geb_w2_" für Wohnung 2

    geraete_nr = st.text_input("Geräte-Nr.:", placeholder="z.B. 015702396", key=f"{k}geraete_nr")

    # header
    if modus == "kumulierend":
        cols = st.columns([2, 2, 1])
        cols[0].markdown("**Datum**")
        cols[1].markdown("**Zählerstand**")
        cols[2].markdown("**Tausch**")
    else:
        cols = st.columns([2, 2])
        cols[0].markdown("**Datum**")
        cols[1].markdown("**Verbrauch**")

    datum_liste, wert_liste, tausch_liste = [], [], []

    for i in range(anzahl_historie):
        cols = st.columns([2, 2, 1]) if modus == "kumulierend" else st.columns([2, 2])

        datum_wert = cols[0].date_input(f"Datum {i+1}", value=None,
                                        key=f"{k}datum_{i}", label_visibility="collapsed")
        wert = cols[1].number_input(f"Wert {i+1}", min_value=0.0, value=0.0, step=1.0,
                                    format="%.2f", key=f"{k}wert_{i}", label_visibility="collapsed")
        tausch = False
        if modus == "kumulierend":
            tausch = cols[2].checkbox(f"Tausch {i+1}", value=False,
                                      key=f"{k}tausch_{i}", label_visibility="collapsed")

        if datum_wert is not None:              # nur ausgefüllte Zeilen übernehmen
            datum_liste.append(datum_wert)
            wert_liste.append(wert)
            tausch_liste.append(tausch)

    return geraete_nr, datum_liste, wert_liste, tausch_liste


def baue_verbrauch(datum_liste, wert_liste, tausch_liste, modus) -> pd.DataFrame:
    """ Zählerstände -> Verbrauch (nutzt die vorhandenen utils) """
    if modus == "kumulierend":
        return berechne_verbrauch_aus_zaehlerstand(wert_liste, datum_liste, tausch_liste)
    return konvertiere_zu_dataframe(datum_liste, wert_liste, 'Verbrauch')


def baue_monatstabelle(verbrauch_je_wohnung: dict) -> pd.DataFrame:
    """ Alle Wohnungen in eine lange Tabelle: Wohnung | Monat | Verbrauch """
    teile = []
    for name, daten in verbrauch_je_wohnung.items():
        teile.append(pd.DataFrame({
            'Wohnung': name,
            'Monat': pd.to_datetime(daten['Datum']).dt.to_period('M').astype(str),
            'Verbrauch': daten['Verbrauch'].values
        }))
    return pd.concat(teile, ignore_index=True)


def zeige_wohnung(ergebnis: pd.DataFrame, wohnung: str):
    """ Im Wohnungs-Tab: Status jedes Monats dieser Wohnung """
    zeilen = ergebnis[ergebnis['Wohnung'] == wohnung]

    anomalien = zeilen['Status'].isin([STATUS_ANOMALIE, STATUS_OHNE_HAUS]).sum()
    hinweise = (zeilen['Status'] == STATUS_HINWEIS).sum()

    if anomalien:
        st.warning(f"⚠️ {anomalien} Anomalie(n), {hinweise} Hinweis(e)")
    elif hinweise:
        st.info(f"🟡 Keine Anomalie, aber {hinweise} Hinweis(e): das ganze Haus hat sich verändert")
    else:
        st.success("✅ Keine Anomalien")

    # Verlauf: Wohnung vs. Durchschnitt der anderen bewohnten Wohnungen
    st.line_chart(zeilen.set_index('Monat')[['Verbrauch', 'Haus_Mittel']]
                  .rename(columns={'Haus_Mittel': 'Ø andere Wohnungen'}))

    st.dataframe(
        zeilen.drop(columns='Wohnung').round(2),
        use_container_width=True, hide_index=True
    )


def zeige_gebaeude_gesamt(ergebnis: pd.DataFrame):
    """ Tab "Gebäude-Vergleich": Status aller Monate × aller Wohnungen """
    st.markdown("#### Status je Monat und Wohnung")
    matrix = ergebnis.pivot_table(index='Monat', columns='Wohnung', values='Status', aggfunc='first')
    st.dataframe(matrix.map(lambda x: x[:1] if isinstance(x, str) else ''),  # nur das Symbol
                 use_container_width=True)
    st.markdown(LEGENDE)

    st.markdown("#### Monatsverbrauch je Wohnung")
    st.line_chart(ergebnis.pivot_table(index='Monat', columns='Wohnung', values='Verbrauch'))

    auffaellig = ergebnis[ergebnis['Status'].isin([STATUS_ANOMALIE, STATUS_OHNE_HAUS, STATUS_HINWEIS])]
    if not auffaellig.empty:
        st.markdown("#### Auffällige Monatswerte")
        st.dataframe(auffaellig.round(2), use_container_width=True, hide_index=True)


def gebaeude_ansicht(einstellungen: dict, modus: str, methode_key: str):
    """
    Hauptfunktion der Gebäude-Ansicht (wird aus app.py main() aufgerufen).

    Args:
        einstellungen: Sidebar-Einstellungen aus app.py (methode, threshold, anzahl_historie)
        modus: "kumulierend" oder "reset"
        methode_key: horizontale Methode als Kurzname ("classic", "mad", "loo")
    """
    geb_einst = gebaeude_sidebar()
    meta = input_gebaeude_meta()

    button_bereich = st.container()          # Buttons erscheinen ÜBER den Tabs

    namen = [f"Wohnung {n}" for n in range(1, geb_einst['anzahl_wohnungen'] + 1)]
    tabs = st.tabs(namen + ["🏢 Gebäude-Vergleich"])

    # Eingaben pro Wohnung einsammeln
    eingaben = {}
    for nr, (name, tab) in enumerate(zip(namen, tabs), start=1):
        with tab:
            eingaben[name] = input_wohnung(nr, einstellungen['anzahl_historie'], modus)

    with button_bereich:
        col1, col2, _ = st.columns([1, 1, 1])
        reset_button = col1.button("Zurücksetzen", use_container_width=True)
        analyse_button = col2.button("Analyse starten (alle Wohnungen)", type="primary",
                                     use_container_width=True)

    if reset_button:
        for key in [k for k in st.session_state.keys() if k.startswith(KEY_PREFIX)]:
            del st.session_state[key]
        st.rerun()

    if not analyse_button:
        return

    # Verbrauch je Wohnung berechnen (leere Tabs = Leerstand -> fallen hier schon raus)
    verbrauch_je_wohnung = {}
    for name, (geraete_nr, datum, wert, tausch) in eingaben.items():
        if len(datum) >= 2 or (modus == "reset" and len(datum) >= 1):
            verbrauch_je_wohnung[name] = baue_verbrauch(datum, wert, tausch, modus)

    if not verbrauch_je_wohnung:
        st.error("Keine Daten eingetragen.")
        return

    ergebnis = pruefe_gebaeude(
        baue_monatstabelle(verbrauch_je_wohnung),
        methode_key,
        einstellungen['threshold'],
        geb_einst['threshold_haus']
    )

    # Ergebnisse unter die Eingaben in den jeweiligen Tab schreiben
    for name, tab in zip(namen, tabs):
        with tab:
            st.divider()
            if name not in verbrauch_je_wohnung:
                st.info("Keine Daten -> wird als Leerstand behandelt.")
                continue
            zeige_wohnung(ergebnis, name)

    with tabs[-1]:
        zeige_gebaeude_gesamt(ergebnis)
