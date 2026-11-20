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
  Preis-Leistungs-Index.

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
gekennzeichnet werden. Unbekannte Werte ergeben keinen Cost-per-Use. Der
Preis-Leistungs-Index ist der Rohquotient `Quality Score / Cost-per-Use`, auf
vier Dezimalstellen gerundet (Quality-Punkte * Nutzung / Waehrungseinheit); er
ist nicht benchmark-normalisiert und nur bei bekanntem Quality Score und
Cost-per-Use definiert. Bei Cost-per-Use von null bleibt der Index undefiniert.

Alle Berechnungen sind deterministisch. Diese technische Methodik ist noch
kein inhaltlich validierter Bewertungsstandard. Ein synthetischer Testwert ist
Testdaten und keine echte Produktbewertung.

Die Anwendung enthaelt keine Produktdaten und erzeugt keine Bewertungen,
Quellen oder Produktfakten. Quellen und Bewertungen muessen spaeter unabhaengig
recherchiert und nachvollziehbar eingegeben werden.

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
