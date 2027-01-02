import type { APIRoute } from "astro";

/** Az AI- és LLM-alapú motorok számára készített összefoglaló (llms.txt). */
export const GET: APIRoute = ({ site }) => {
  if (!site) throw new Error("SITE_URL is required to build llms.txt");
  const base = site.origin;
  const body = `# dunaihajok.hu

> A Dunán saját AIS-vevővel észlelt hajók háromnyelvű (hu/en/de) katalógusa és adatlapjai. Független, nem hivatalos, saját célú projekt; az adatok tájékoztató jellegűek, nem használhatók hivatalos hajózási információként.

## Nyelvek / Languages

- [Magyar](${base}/hu/)
- [English](${base}/en/)
- [Deutsch](${base}/de/)

## Fő oldalak / Key pages

- [Főoldal](${base}/hu/): a legutóbb észlelt dunai hajók képes kedvcsinálója és belépő a katalógusba.
- [Hajókatalógus](${base}/hu/duna/hajok/): a Dunán észlelt hajók kereshető katalógusa név, azonosító, típus, üzemeltető és utolsó ismert helyzet szerint.
- [AIS vevő](${base}/hu/ais-vevo/): a saját AIS-vevő (bud01, Budapest) állapota, utolsó betöltése és közelítő GPS-koordinátája.
- [Adatforrások](${base}/hu/forrasok/): a felhasznált adatforrások és felhasználási feltételeik.
- [Hajótípusok](${base}/hu/hajotipusok/): a katalógus hajótípusai típuskód, kategória és meghajtás szerint.
- [Kikötők](${base}/hu/kikotok/): a Dunához rendelt nyilvántartott kikötők és vízi létesítmények.
- [Zsilipek](${base}/hu/zsilipek/): zsilipek kamraméretekkel, áthaladási idővel és kapcsolódó kikötővel.
- [Folyószakaszok](${base}/hu/szakaszok/): dunai folyószakaszok országkóddal és folyókilométer-tartománnyal.
- [Üzemeltetők](${base}/hu/uzemeltetok/): hajóüzemeltetők flottáikkal.
- [Cikkek](${base}/hu/cikkek/): cikkek és háttérinformációk a dunai hajózásról.
- [Az oldalról](${base}/hu/about/): mi ez az oldal, mire nem jó, honnan származnak az adatok és a licenc.
- [Észrevétel](${base}/hu/visszajelzes/): hibás adat jelzése vagy hiányzó hajó bejelentése.

## Licenc / License

Az oldal tartalma és adatai kizárólag személyes, magáncélú használatra vehetők igénybe. Tilos a kereskedelmi felhasználás, valamint az adatok újbóli közzététele vagy terjesztése az üzemeltető előzetes engedélye nélkül.

The content and data of this site may be used solely for personal, private purposes. Commercial use and any republication or distribution of the data without the operator's prior permission are prohibited.

## További információk / More

- [Sitemap](${base}/sitemap.xml)
- [Adatforrások](${base}/hu/forrasok/)
- [Kapcsolat: észrevétel](${base}/hu/visszajelzes/)
`;
  return new Response(body, {
    headers: { "Content-Type": "text/plain; charset=utf-8" },
  });
};
