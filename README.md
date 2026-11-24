# Product Trust App

Grundgeruest einer transparenten Bewertungsplattform fuer Lebensmittel,
Kosmetik und Textilien. Die Anwendung trennt Datenbeschaffung, Pydantic-
Datenmodelle und deterministische Berechnung.

## Architektur

- `data/sources/`: Open-Facts-Katalogsuche und Quellenmetadatenpruefung.
- `data/catalog_store.py`: lokale Produktakte sowie ein zeitlich begrenzter
  Cache fuer externe Barcode-Abfragen.
- `data/products/`: bleibt bewusst frei von Beispiel- oder erfundenen
  Produktfakten.
- `schemas/`: Validierte Produkt-, Bewertungs-, Quellen- und API-Modelle.
- `scoring/`: Reine Funktionen fuer den Pillar-Score und Cost per Use.
- `agents/` und `schemas/research.py`: Anbieterneutrale Verträge fuer
  Fachrecherche und belegte Feststellungen.
- `main.py`: FastAPI-Endpunkte fuer Health-Check, Score, Cost per Use und
  Produktvergleiche.

## Produktakte und Research-Agenten

Ein Barcode-Katalog ist ein Produktregister, kein Recherche-Agent: der Barcode
schlägt einen Datensatz nach, sofern ein Anbieter ihn kennt. Die Demo nutzt die
aktuelle Open-Facts-API v3 (v2 ist dort als veraltet markiert) und fragt für
Lebensmittel bei konfiguriertem `USDA_FDC_API_KEY` zusätzlich USDA FoodData
Central nach einer exakten GTIN-Übereinstimmung ab. Kosmetik und Textilien
nutzen Open Beauty Facts bzw. Open Products Facts. Das sind keine vollständigen
oder universellen Produktdatenbanken. Yuka und CodeCheck sind keine
konfigurierten Datenquellen und werden nicht automatisiert abgefragt.

USDA FoodData Central verlangt einen data.gov-API-Key; hinterlege ihn lokal als
Umgebungsvariable `USDA_FDC_API_KEY`. Die USDA-Nährwerte werden mit Einheit und
Originalquelle angezeigt und nicht automatisch in einen Score umgerechnet.

Erfolgreiche externe Abfragen werden lokal 30 Tage, Nicht-Treffer 1 Tag
zwischengespeichert. `?refresh=true` erzwingt eine neue Katalogabfrage. Wenn eine
Bewertung mit einem Barcode gespeichert wird, merkt sich die lokale Produktakte
Name und Marke für spätere Scans derselben App-Installation. Solche manuell
eingegebenen Angaben werden als nicht extern verifiziert gekennzeichnet; sie
werden nicht automatisch in einen öffentlichen oder global geteilten Katalog
übertragen.
Fachrecherche-Ergebnisse werden pro genauer Produktidentität einen Tag lokal
zwischengespeichert. Fehlerhafte Quellenläufe werden nicht gecacht;
`POST /api/research?refresh=true` erzwingt eine erneute Recherche.

Die Recherche-Pipeline trennt sechs Fachbereiche (Inhaltsstoffe, Gesundheit,
Siegel, Nachhaltigkeit/ESG, Herkunft/Regionalität und Leistung/Lebenszyklus).
`POST /api/research` führt die Fach-Agenten aus; jeder liefert belegte
Feststellungen oder einen sichtbaren Status wie „keine Daten“,
„nicht angebunden“ oder „Quelle fehlgeschlagen“. Der Herkunfts-Agent fragt
eAmbrosia über dessen offizielle REST-API ab; alle Fach-Agenten suchen
produktbezogene Quellen über Tavily. Ein eAmbrosia-Treffer ist nur ein
Namenskandidat: Er beweist weder, dass das einzelne Produkt die Angabe führen
darf, noch dass die Spezifikation eingehalten wird. Websuchtreffer werden als
Prüfhinweise mit URL und Ausschnitt ausgegeben, nicht als verifizierte Tatsachen.
Treffer werden vor ihrer Anzeige deterministisch nach GTIN, Marke und Produktname
den Relevanzstufen A-D zugeordnet. Für mehrdeutige Treffer kann Gemini mit
strukturierter Ausgabe verwendet werden; dafür muss lokal `GEMINI_API_KEY`
gesetzt sein. Ohne Schlüssel werden nicht sicher zuordenbare Treffer konservativ
als Stufe D markiert und bleiben in den Rechercheergebnissen abrufbar.
Tavily erhält dafür Produktname, Marke und gegebenenfalls GTIN; es werden keine
Nutzerdaten an die Suchanfragen angehängt. Die Zusammenfassung wird mit
versionierten Regeln aus A-/B-Treffern erzeugt; C erscheint separat und D wird
nicht dafür verwendet. Aussagen werden mit Treffer-IDs belegt und vor der
Anzeige auf Sprache, Relevanzstufe und Zutaten-/Produktbezug geprüft.
Das Gemini-Modell ist per `GEMINI_MODEL` konfigurierbar (Standard
`gemini-3.5-flash-lite`); nach wiederholten 429/503-Fehlern oder einem nicht
verfügbaren Modell wird `GEMINI_FALLBACK_MODEL` (Standard `gemini-3.8-flash`)
verwendet. API-Schlüssel werden ausschließlich aus `GEMINI_API_KEY` gelesen
und nicht protokolliert. KI-Zusammenfassungen bleiben bis zur Prüfung der
Originalquellen vorläufig. Tavily-Keyless-Suche ist rate-limitiert;
für zuverlässigere Suchen sollte lokal `TAVILY_API_KEY` gesetzt werden. Bei
HTTP 429 werden die betroffenen Agenten als fehlgeschlagen angezeigt, statt
einen erfolgreichen Recherchelauf vorzutäuschen.

`GET /api/research/sources` listet Quellen und Integrationsstatus. CosIng, ECHA
CL Inventory, EU Safety Gate und weitere offizielle Verzeichnisse sind für
passende Fach-Agenten aufgeführt; wo kein stabiler öffentlicher Adapter
bestätigt ist, werden sie nicht durch fragiles Scraping ersetzt. Hersteller-,
Marken-, Händler-, Supermarkt- und Distributor-Websites werden über Tavily
gesucht. Unternehmensangaben und Händlerlistings bleiben als Eigenangaben bzw.
Hinweise gekennzeichnet und müssen auf der Originalseite verifiziert und bei
Bedarf mit unabhängigen Quellen abgeglichen werden. Yuka- oder CodeCheck-Inhalte
werden nicht ohne passende öffentliche API oder Nutzungsvereinbarung abgefragt.

Die Agenten liefern derzeit Rechercheergebnisse, aber noch keinen automatischen
Zahlenscore. Dafür ist eine fachlich freigegebene, säulenspezifische Rubrik
nötig; die gewichtete Gesamtformel ersetzt diese Regeln nicht. Fehlende
Rechercheadapter und Daten werden ausdrücklich offengelegt, nicht geschätzt.

## Quellen- und Bewertungsprozess

`POST /sources/verify` prueft HTTPS, die serverseitig konfigurierte
URL-Domaenenliste und ob der deklarierte Quellentyp
einen belegten Score stuetzen kann. Die App ruft die URL nicht ab und bestaetigt
damit weder die Publisher-Identitaet noch Seiteninhalt oder Tatsachenbehauptung.
Unbekannte Domaenen und ungeeignete
Quellentypen werden fuer menschliche Pruefung markiert. Die Liste wird ueber
`PRODUCT_TRUST_TRUSTED_SOURCE_DOMAINS` als kommaseparierte URL-Domaenen
konfiguriert; ohne Konfiguration gilt keine Domaene als vorab zugelassen.
Automatisch bestandene Checks sind keine Inhaltsverifikation.

Bewertete Saeulen muessen eine `rubric_version` und bei DOCUMENTED eine
`scoring_rationale` enthalten. Jeder Beleg benoetigt ausserdem einen
`source_excerpt` und `source_locator` (z. B. Abschnitt oder Seitenangabe).
Damit bleiben Rubrikversion, Begruendung und konkrete Belegstelle am Score
erhalten. Die fachlichen Kriterien zur
automatischen Score-Ableitung sind noch nicht festgelegt; bis dahin werden
Scores nicht automatisch aus Produktfakten erfunden oder abgeleitet.
Vollstaendige Score-Laeufe werden lokal in SQLite protokolliert. Faelle mit
Review-Flag erscheinen unter `GET /review-queue`. Der Datenbankpfad kann ueber
`PRODUCT_TRUST_DATABASE` gesetzt werden; standardmaessig liegt sie unter
`data/product-trust.sqlite3` und wird nicht in Git eingecheckt.
Die Review-Queue ist derzeit lesbar, aber noch nicht abschliessbar; dafuer
braucht es einen authentifizierten Reviewer-Workflow.

## Bewertungsprinzip

`POST /scores` berechnet den Quality Score als gewichtete Summe:
Inhaltsstoffe/Materialien 35 %, Siegel 25 %, ESG 20 % und Performance/LCA 20 %.
Ergebnisse werden auf zwei Dezimalstellen gerundet. Ein belegter Saeulenscore
erfordert mindestens einen Beleg mit Quelle, Herausgeber, URL und Abrufdatum.
Als ausreichende Quellentypen fuer einen dokumentierten Score gelten nur Behoerden,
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

Die Anwendung enthaelt noch keinen vollständigen oder global geteilten
Produktkatalog und erzeugt keine Quellen oder Produktfakten. Sie speichert
bewertete Barcode-Produkte lediglich lokal für spätere Scans. Die Demo kann
Katalogdaten der Open Facts-Dienste per Barcode abrufen und zum Vorbefuellen
anzeigen. Diese
gemeinschaftlich gepflegten Angaben koennen unvollstaendig oder fehlerhaft sein
und gelten weder als verifizierte Tatsachen noch als Belege fuer einen Score.
Quellen und Bewertungen muessen unabhaengig geprueft und nachvollziehbar
eingegeben werden.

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

Die browserbasierte Demo ist unter `http://127.0.0.1:8000/` erreichbar. Der
geführte Ablauf bietet Barcode-Suche oder manuelle Produkterfassung. Danach
kann die Quellenrecherche gestartet werden: eAmbrosia ist strukturiert
angebunden, und Tavily findet Produkt-, Hersteller- und Handelsseiten für die
Fach-Agenten. Die übrigen Datenbankportale werden nicht automatisch ausgelesen.
Rechercheergebnisse belegen Hinweise, erstellen aber noch keinen automatischen
Score. Die vier Bewertungsbereiche können weiterhin manuell ausgefüllt werden;
ein Gesamtwert wird nur bei vollständiger, belegter oder klar als Schätzung
markierter Bewertung berechnet. Bildbasierte Produkterkennung sowie
automatisierte Recherche auf Hersteller-, Händler- und Supermarkt-Websites sind
noch nicht angebunden. Barcode-Abfragen funktionieren; manuell bestätigte
Produktnamen und Marken können nach einer Bewertung lokal für weitere Scans
gespeichert werden.
Für die Katalogsuche braucht der laufende Server eine Internetverbindung.

## Tests

```bash
python -m unittest discover -s tests -v
python -m pytest
```

Der optionale Gemini-Live-Smoke-Test wird ohne `GEMINI_API_KEY` übersprungen.
Die synthetischen Testwerte dienen ausschliesslich der technischen Pruefung und
sind keine Produktbewertungen.
