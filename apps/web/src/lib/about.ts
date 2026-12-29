/**
 * Az About oldal szövegei: mi ez az oldal valójában, mire nem jó, és a
 * licenc (csak magáncélú felhasználás).
 */
export const aboutMessages = {
  hu: {
    eyebrow: "Az oldalról",
    title: "Mi ez az oldal?",
    lead: "A dunaihajok.hu független, nem hivatalos, saját célú projekt: a Dunán egyetlen saját AIS-vevő által észlelt hajók háromnyelvű katalógusa és adatlapjai.",
    whatTitle: "Mi ez valójában?",
    what: "A katalógus azt mutatja, amit a budapesti AIS-vevő (bud01) észlel. Célja, hogy a hajók adatai kereshetően, forrásmegjelöléssel és idővel ellátva jelenjenek meg; a szerkesztői javítások auditáltak, és az AIS-ből érkező érték nem írja felül az ellenőrzött adatot.",
    limitsTitle: "Mire nem jó?",
    limits:
      "A katalógus nem teljes: a vevő a budapesti Duna-szakaszt látja, néhány tíz kilométeres hatótávolsággal. Nincs térkép, nincs folyamatos élő frissítés, nincs útvonal- és ETA-tervezés, és a balatoni hajók nem jelennek meg. A weboldal statikus, ezért a legutóbbi build állapotát mutatja; az adatok hiányosak vagy pontatlanok lehetnek, és nem használhatók hivatalos hajózási tájékoztatásként.",
    dataTitle: "Honnan származnak az adatok?",
    data: "Az adatok AIS-üzenetekből, nyilvános vagy engedéllyel használt forrásokból és szerkesztői javításokból származnak. Minden mező eredete az adatlapon látható; a források és felhasználási feltételeik az Adatforrások oldalon olvashatók.",
    licenseTitle: "Licenc – csak magáncélú felhasználás",
    license:
      "Az oldal tartalma és adatai kizárólag személyes, magáncélú használatra vehetők igénybe. Tilos a kereskedelmi felhasználás, valamint az adatok újbóli közzététele vagy terjesztése az üzemeltető előzetes engedélye nélkül.",
    aisLink: "AIS vevő",
    sourcesLink: "Adatforrások",
    feedbackLink: "Észrevétel",
  },
  en: {
    eyebrow: "About",
    title: "What is this site?",
    lead: "dunaihajok.hu is an independent, non-official, self-run project: a trilingual catalogue and vessel sheets for vessels observed on the Danube by a single own AIS receiver.",
    whatTitle: "What it really is",
    what: "The catalogue shows what the Budapest AIS receiver (bud01) observes. Its aim is to present vessel data in a searchable form with sources and timestamps; editorial corrections are audited, and a value received via AIS does not overwrite verified data.",
    limitsTitle: "What it is not",
    limits:
      "The catalogue is not complete: the receiver observes the Budapest section of the Danube with a range of a few tens of kilometres. There is no map, no continuous live update, no route or ETA planning, and vessels on Lake Balaton do not appear. The website is static, so it shows the latest build; data may be incomplete or inaccurate and must not be used as official navigation information.",
    dataTitle: "Where does the data come from?",
    data: "Data comes from AIS messages, public or permitted sources, and editorial corrections. The origin of each field is shown on the vessel sheet; sources and their terms of use are listed on the Data sources page.",
    licenseTitle: "License – private use only",
    license:
      "The content and data of this site may be used solely for personal, private purposes. Commercial use and any republication or distribution of the data without the operator's prior permission are prohibited.",
    aisLink: "AIS receiver",
    sourcesLink: "Data sources",
    feedbackLink: "Feedback",
  },
  de: {
    eyebrow: "About",
    title: "Was ist diese Website?",
    lead: "dunaihajok.hu ist ein unabhängiges, nicht amtliches, privat betriebenes Projekt: ein dreisprachiger Katalog und Schiffsdatenblätter für Schiffe, die auf der Donau von einem eigenen AIS-Empfänger erfasst werden.",
    whatTitle: "Was es wirklich ist",
    what: "Der Katalog zeigt, was der Budapester AIS-Empfänger (bud01) wahrnimmt. Ziel ist es, Schiffsdaten durchsuchbar, mit Quellenangabe und Zeitangabe darzustellen; redaktionelle Korrekturen werden protokolliert, und ein per AIS empfangener Wert überschreibt keine geprüften Daten.",
    limitsTitle: "Was es nicht ist",
    limits:
      "Der Katalog ist nicht vollständig: Der Empfänger erfasst den Budapester Abschnitt der Donau mit einer Reichweite von einigen zehn Kilometern. Es gibt keine Karte, keine laufende Live-Aktualisierung, keine Routen- oder ETA-Planung, und Schiffe auf dem Balaton erscheinen nicht. Die Website ist statisch und zeigt daher den Stand des letzten Builds; die Daten können unvollständig oder ungenau sein und sind keine amtliche Schifffahrtsinformation.",
    dataTitle: "Woher stammen die Daten?",
    data: "Die Daten stammen aus AIS-Nachrichten, öffentlichen oder erlaubten Quellen und redaktionellen Korrekturen. Die Herkunft jedes Feldes ist auf dem Schiffsdatenblatt sichtbar; Quellen und Nutzungsbedingungen stehen auf der Seite Datenquellen.",
    licenseTitle: "Lizenz – nur für privaten Gebrauch",
    license:
      "Die Inhalte und Daten dieser Website dürfen ausschließlich für persönliche, private Zwecke verwendet werden. Die kommerzielle Nutzung sowie die Weitergabe oder Veröffentlichung der Daten ohne vorherige Zustimmung des Betreibers sind untersagt.",
    aisLink: "AIS-Empfänger",
    sourcesLink: "Datenquellen",
    feedbackLink: "Hinweis",
  },
} as const;
