# Product Trust App

Grundgeruest einer transparenten Bewertungsplattform fuer Lebensmittel,
Kosmetik und Textilien. Die Anwendung trennt Datenbeschaffung, Pydantic-
Datenmodelle und deterministische Berechnung.

## Architektur

- `data/sources/`: Schnittstelle fuer kuenftige Produktdatenquellen; es gibt
  noch keine angebundenen Anbieter und keine Datenbeschaffung zur Laufzeit.
- `data/products/`: bleibt bewusst frei von Beispiel- oder erfundenen
  Produktfakten.
- `schemas/`: Validierte Produkt-, Bewertungs-, Quellen- und API-Modelle.
- `scoring/`: Reine Funktionen fuer den Pillar-Score und Cost per Use.
- `agents/`: Reservierte Module fuer spaetere Analysen; es sind keine KI-Agenten
  oder kostenpflichtigen APIs implementiert.
- `main.py`: FastAPI-Endpunkte fuer Health-Check, Score, Cost per Use und
  Produktvergleiche.

## Bewertungsprinzip

`POST /scores` berechnet den Quality Score als gewichtete Summe:
Inhaltsstoffe/Materialien 35 %, Siegel 25 %, ESG 20 % und Performance/LCA 20 %.
Ergebnisse werden auf zwei Dezimalstellen gerundet. Ein belegter Saeulenscore
erfordert mindestens einen Beleg mit Quelle, Herausgeber, URL und Abrufdatum.
Als ausreichende Belege fuer einen dokumentierten Score gelten nur Behoerden,
Zertifizierer, peer-reviewte Studien, Unternehmensberichte und NGO-Berichte.
Herstellerangaben, Haendlerseiten und sonstige Quellen reichen nicht aus.
Widerspruechliche Belege muessen an die menschliche Pruefung weitergegeben und
mit einem Grund versehen werden.
Schätzungen benötigen eine dokumentierte Berechnungsgrundlage und fließen
gekennzeichnet in den Gesamtwert ein und markieren den Bericht ebenfalls fuer
eine menschliche Pruefung. Der Bericht fasst Pruefgruende mit dem Saeulennamen
als Praefix zusammen. Unbekannte Saeulen bleiben ohne Score; solange eine Saeule
unbekannt ist, wird kein Gesamtwert berechnet.

Der Cost-per-Use-Rechner teilt Kaufpreis durch Nutzungseinheiten und rundet auf
vier Dezimalstellen. Beide Eingaben können als belegt, geschätzt oder unbekannt
gekennzeichnet werden. Unbekannte Werte ergeben keinen Cost-per-Use.

Der Preis-Leistungs-Index (PLI) vergleicht nur Produkte derselben
Vergleichsgruppe und Nutzungseinheit. Er wird als
`PLI = Q / (CPU / CPU_benchmark) ^ 0.6` berechnet. `CPU_benchmark` ist der
Median der bekannten, positiven Cost-per-Use-Werte der verglichenen Produkte;
bei einer geraden Anzahl wird der Mittelwert der beiden mittleren Werte
verwendet. Ein Benchmark erfordert mindestens zwei solche Produkte; bei weniger
als fünf ist der Vergleich als indikativ gekennzeichnet. Bei `Q < 30` wird kein
Index ausgewiesen. Exponent 0.6 und Qualitätsuntergrenze 30 sind feste
Arbeitsannahmen der Methodik und keine empirisch validierten oder per API
änderbaren Parameter. Der Index wird auf vier Dezimalstellen gerundet.

Alle Berechnungen sind deterministisch. Diese technische Methodik ist noch
kein inhaltlich validierter Bewertungsstandard. Ein synthetischer Testwert ist
Testdaten und keine echte Produktbewertung.

Die Anwendung enthaelt keine Produktdaten und erzeugt keine Bewertungen,
Quellen oder Produktfakten. Quellen und Bewertungen muessen spaeter unabhaengig
recherchiert und nachvollziehbar eingegeben werden.

Produktvergleiche sind nur innerhalb derselben Vergleichsgruppe sinnvoll; die
Gruppe unterscheidet Produkttypen genauer als die grobe Kategorie Lebensmittel,
Kosmetik oder Textilien. Cost per Use weist ausserdem die Nutzungseinheit aus
(zum Beispiel Portion oder Anwendung), damit Kosten nur bei gleicher Einheit
verglichen werden.

## Lokaler Start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Die API-Dokumentation ist anschliessend unter `/docs` verfuegbar. Fuer die
Nutzung in Produktion muessen Quellpruefung, Speicherung und ein fachlich
validierter Bewertungsmassstab noch ergaenzt werden.

## Tests

```bash
python -m unittest discover -s tests -v
```

Die synthetischen Testwerte dienen ausschliesslich der technischen Pruefung und
sind keine Produktbewertungen.
