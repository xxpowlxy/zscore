"""
Gebäude-Ansicht: mehrere Wohnungen in Tabs + vertikaler Vergleich

Pro Wohnung (Tab "Wohnung 1", "Wohnung 2", ...):
    horizontal -> Verbrauch der Wohnung vs. ihre eigene Historie (gewählte Methode aus der Sidebar)

Letzter Tab "Gebäude-Vergleich":
    vertikal   -> Monatsverbrauch jeder Wohnung vs. die anderen Wohnungen im selben Monat

ZURÜCKBAUEN:
    - schnell:     in app.py  GEBAEUDE_MODUS = False  setzen -> alte Einzelgeräte-Ansicht
    - komplett:    git checkout main  (alles liegt im Branch feature/gebaeude-vergleich)
"""

import streamlit as st
import pandas as pd

from models.gebaeude_vergleich import (
    pruefe_gebaeude_monat,
    DEFAULT_THRESHOLD_GEBAEUDE,
    MIN_NACHBARN
)
from utils.data_processing import (
    berechne_verbrauch_aus_zaehlerstand,
    konvertiere_zu_dataframe
)
from utils.visualization import plot_anomalie_erkennung


# ============================================================
# KONFIGURATION
# ============================================================
ANZAHL_WOHNUNGEN_DEFAULT = 3
MAX_WOHNUNGEN = 10
KEY_PREFIX = "geb_"                      # alle Eingabefelder dieser Ansicht beginnen damit (für Reset)
GERAETE_TYPEN = ['EHKV', 'WMZ', 'KWZ', 'WWZ', 'STR']
FARBE_ANOMALIE = 'background-color: #f8d7da'   # hellrot für auffällige Zellen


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

        threshold_gebaeude = st.slider(
            "Schwelle Gebäude-Score (MAD)",
            min_value=1.5,
            max_value=6.0,
            value=DEFAULT_THRESHOLD_GEBAEUDE,
            step=0.1,
            help="Ab diesem |Score| weicht eine Wohnung auffällig vom Rest des Hauses ab"
        )

        st.caption(f"Prüfbar ab {MIN_NACHBARN + 1} Wohnungen. "
                   "Aussagekräftig erst ab ca. 5 Wohnungen.")

    return {
        'anzahl_wohnungen': int(anzahl_wohnungen),
        'threshold_gebaeude': threshold_gebaeude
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


def zeige_horizontal(daten: pd.DataFrame, einstellungen: dict, analyse_fn, min_datenpunkte: int):
    """ Horizontale Prüfung einer Wohnung gegen ihre eigene Historie """
    st.markdown("#### Horizontal: Wohnung vs. eigene Historie")

    if len(daten) < min_datenpunkte:
        st.info(f"Nur {len(daten)} Verbrauchswerte - mindestens {min_datenpunkte} nötig.")
        return

    ergebnis = analyse_fn(daten, einstellungen['methode'], einstellungen['threshold'])
    methode_key = "loo" if "Leave-One-Out" in einstellungen['methode'] else "classic"

    if methode_key == "loo":
        if ergebnis['ist_anomalie']:
            st.warning(f"⚠️ Letzter Wert ({ergebnis['letzter_wert']:.2f}) ist eine **Anomalie** "
                       f"(Z = {ergebnis['z_score']:.2f})")
        else:
            st.success(f"✅ Letzter Wert ({ergebnis['letzter_wert']:.2f}) im Normalbereich "
                       f"(Z = {ergebnis['z_score']:.2f})")
    else:
        anzahl = int(sum(ergebnis['anomalien']))
        if anzahl > 0:
            st.warning(f"⚠️ {anzahl} Anomalie(n) in der Historie")
        else:
            st.success("✅ Keine Anomalien in der Historie")

    st.pyplot(plot_anomalie_erkennung(daten, ergebnis, methode_key))


def berechne_vertikal(verbrauch_je_wohnung: dict, meta: dict, threshold: float) -> pd.DataFrame:
    """
    Vertikale Prüfung für jeden Monat: jede Wohnung vs. die anderen Wohnungen.

    Die Verbräuche werden dem Monat ihres Ablesedatums zugeordnet.
    Mehrere Werte einer Wohnung im selben Monat werden summiert.
    """
    # 1. alle Wohnungen in eine lange Tabelle: Gebaeude | Mieter | Typ | Monat | Verbrauch
    teile = []
    for name, daten in verbrauch_je_wohnung.items():
        teil = pd.DataFrame({
            'Gebaeude': meta['anlagen_nr'] or 'Gebäude',
            'Mieter': name,
            'Typ': meta['geraete_typ'],
            'Monat': pd.to_datetime(daten['Datum']).dt.to_period('M').astype(str),
            'Verbrauch': daten['Verbrauch'].values
        })
        teile.append(teil)
    lang = pd.concat(teile, ignore_index=True)

    # 2. jeden Monat einzeln prüfen
    ergebnisse = []
    for monat in sorted(lang['Monat'].unique()):
        res = pruefe_gebaeude_monat(lang, meta['anlagen_nr'] or 'Gebäude',
                                    meta['geraete_typ'], monat, threshold)
        res['Monat'] = monat
        ergebnisse.append(res)

    return pd.concat(ergebnisse, ignore_index=True)


def zeige_vertikal_kurz(vertikal: pd.DataFrame, wohnung: str):
    """ Im Wohnungs-Tab: Ergebnis des Gebäude-Vergleichs für den letzten Monat dieser Wohnung """
    st.markdown("#### Vertikal: Wohnung vs. andere Wohnungen (letzter Monat)")

    zeilen = vertikal[vertikal['Mieter'] == wohnung]
    if zeilen.empty:
        st.info("Keine Verbrauchswerte für den Vergleich.")
        return

    z = zeilen.iloc[-1]                     # letzter Monat (Monate sind sortiert)
    if not z['pruefbar']:
        st.info(f"{z['Monat']}: nicht prüfbar - {z['grund']}")
    elif z['ist_anomalie']:
        st.warning(f"⚠️ {z['Monat']}: {z['verhaeltnis']:.2f}× Gebäude-Median "
                   f"({z['Verbrauch']:.2f} vs. {z['median_nachbarn']:.2f}), Score = {z['score']:.2f}")
    else:
        st.success(f"✅ {z['Monat']}: {z['verhaeltnis']:.2f}× Gebäude-Median, Score = {z['score']:.2f}")


def zeige_vertikal_gesamt(vertikal: pd.DataFrame):
    """ Tab "Gebäude-Vergleich": alle Monate × alle Wohnungen """
    st.markdown("#### Monatsverbrauch je Wohnung")
    verbrauch = vertikal.pivot_table(index='Monat', columns='Mieter', values='Verbrauch')
    st.line_chart(verbrauch)

    st.markdown("#### Verhältnis zum Gebäude-Median (rot = auffällig)")
    st.caption("1.00 = genau wie der Rest des Hauses, 2.00 = doppelt so viel. "
               "Leer = nicht prüfbar (zu wenig Nachbarn oder Haus-Median ≈ 0).")

    verhaeltnis = vertikal.pivot_table(index='Monat', columns='Mieter', values='verhaeltnis')
    anomalie = vertikal.pivot_table(index='Monat', columns='Mieter',
                                    values='ist_anomalie', aggfunc='max').reindex_like(verhaeltnis)

    # färbt jede Zelle rot, deren ist_anomalie == True ist
    styler = verhaeltnis.style.format("{:.2f}", na_rep="").apply(
        lambda _: anomalie.replace({True: FARBE_ANOMALIE, False: ''}).fillna(''), axis=None
    )
    st.dataframe(styler, use_container_width=True)

    auffaellig = vertikal[vertikal['ist_anomalie']]
    if auffaellig.empty:
        st.success("✅ Keine Wohnung weicht auffällig vom Gebäude ab.")
    else:
        st.warning(f"⚠️ {len(auffaellig)} auffällige(r) Monatswert(e)")
        st.dataframe(
            auffaellig[['Monat', 'Mieter', 'Verbrauch', 'median_nachbarn', 'verhaeltnis', 'score']],
            use_container_width=True, hide_index=True
        )


def gebaeude_ansicht(einstellungen: dict, modus: str, analyse_fn, min_datenpunkte: int):
    """
    Hauptfunktion der Gebäude-Ansicht (wird aus app.py main() aufgerufen).

    Args:
        einstellungen: Sidebar-Einstellungen aus app.py (methode, threshold, anzahl_historie)
        modus: "kumulierend" oder "reset"
        analyse_fn: analyse()-Funktion aus app.py (horizontale Prüfung)
        min_datenpunkte: Mindestanzahl Verbrauchswerte für die horizontale Prüfung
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

    # Verbrauch je Wohnung berechnen
    verbrauch_je_wohnung = {}
    for name, (geraete_nr, datum, wert, tausch) in eingaben.items():
        if len(datum) >= 2 or (modus == "reset" and len(datum) >= 1):
            verbrauch_je_wohnung[name] = baue_verbrauch(datum, wert, tausch, modus)

    if len(verbrauch_je_wohnung) < 2:
        st.error("Mindestens 2 Wohnungen mit Daten nötig.")
        return

    vertikal = berechne_vertikal(verbrauch_je_wohnung, meta, geb_einst['threshold_gebaeude'])

    # Ergebnisse unter die Eingaben in den jeweiligen Tab schreiben
    for name, tab in zip(namen, tabs):
        with tab:
            st.divider()
            if name not in verbrauch_je_wohnung:
                st.info("Keine Daten eingetragen.")
                continue
            zeige_horizontal(verbrauch_je_wohnung[name], einstellungen, analyse_fn, min_datenpunkte)
            zeige_vertikal_kurz(vertikal, name)

    with tabs[-1]:
        zeige_vertikal_gesamt(vertikal)
