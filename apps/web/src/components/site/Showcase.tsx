"use client";
import Image, { type StaticImageData } from "next/image";
import { useState } from "react";
import konfiguraattori from "../../../public/esittely/konfiguraattori.webp";
import sauna from "../../../public/esittely/sauna.webp";
import rakenteet from "../../../public/esittely/rakenteet.webp";
import pohja from "../../../public/esittely/pohja.webp";
import julkisivut from "../../../public/esittely/julkisivut.webp";
import tontti from "../../../public/esittely/tontti.webp";
import katkaisu from "../../../public/esittely/katkaisu.webp";
import portaali from "../../../public/esittely/portaali.webp";
import tuotanto from "../../../public/esittely/tuotanto.webp";
import whitelabel from "../../../public/esittely/whitelabel.webp";

type Shot = { key: string; tab: string; title: string; text: string; img: StaticImageData; alt: string };

const SHOTS: Shot[] = [
  { key: "konfiguraattori", tab: "Konfiguraattori", title: "Valitse malli, säädä mitat, näe hinta heti",
    text: "Asiakas valitsee pohjamallin, liu'uttaa mittoja ja valitsee varusteet. Jokaisen valinnan hintavaikutus näkyy ennen kuin sitä painaa, ja kokonaishinta on koko ajan ruudun alareunassa.",
    img: konfiguraattori, alt: "Konfiguraattori: pohjamallit ja 3D-malli, kokonaishinta alareunassa" },
  { key: "sauna", tab: "Sauna", title: "Saunat lauteita ja kiukaita myöten",
    text: "Suora-, L-, U- tai porraslaude, kiuas ja savupiippu valitaan tuotekirjastosta. Ohjelma tarkistaa, että lauteet ja kiukaan suojaetäisyydet mahtuvat huoneeseen.",
    img: sauna, alt: "Saunan lauteiden muodon valinta konfiguraattorissa" },
  { key: "rakenteet", tab: "Kantavat rakenteet", title: "Ristikot, parret, orret ja pilarit näkyvissä",
    text: "Kattorakenne lasketaan lumikuorman ja jännevälin mukaan ja näytetään 3D:ssä katto sivuun siirrettynä. Mitoituksen vahvistaa aina rakennesuunnittelija.",
    img: rakenteet, alt: "Kattoristikot näkyvissä 3D-mallissa" },
  { key: "pohja", tab: "Pohjapiirros", title: "2D-pohja samasta mallista",
    text: "Huoneet, väliseinät, aukot, terassi ja katon ääriviivat millimetreinä. Kun mittaa muuttaa, 3D, pohja, julkisivut ja hirsiluettelo päivittyvät yhdessä.",
    img: pohja, alt: "L-muotoisen rakennuksen pohjapiirros huoneineen ja terassineen" },
  { key: "julkisivut", tab: "Hirsikaaviot", title: "Jokainen hirsi numeroituna",
    text: "Seinäkohtaiset hirsikaaviot näyttävät jokaisen hirren numeron, pituuden, työstöt ja paikan. Samat tiedot kulkevat katkaisulistaan ja asennusohjeeseen.",
    img: julkisivut, alt: "Seinien hirsikaaviot numeroituine hirsineen" },
  { key: "tontti", tab: "Tontti", title: "Rakennus omalle tontilleen",
    text: "Tonttiraja, pohjoissuunta, rakennusalat ja naapurirakennukset. Ohjelma varoittaa, jos rakennus menee rakennusalan yli, ja piirtää asemapiirroksen.",
    img: tontti, alt: "Rakennus tontilla 3D-näkymässä tonttirajoineen" },
  { key: "katkaisu", tab: "Katkaisu ja hukka", title: "Vähemmän hukkaa jokaisesta aihiosta",
    text: "Katkaisuoptimointi sijoittaa hirret 12,2 metrin aihioihin terän leveyden ja päätyvarojen kanssa ja käyttää ensin varaston ylijäämäpalat. Ostettava ja valmis tilavuus sekä hukka erotellaan.",
    img: katkaisu, alt: "Katkaisusuunnitelma varastopaloineen" },
  { key: "portaali", tab: "Tarjous", title: "Tarjous, kuittaus ja tilaus asiakasportaalissa",
    text: "Asiakas näkee oman projektinsa 3D:nä, kommentoi, saa tarkastetun tarjouksen ja hyväksyy sen. Hyväksytystä tarjouksesta syntyy tilaus ja hankintaluonnos.",
    img: portaali, alt: "Asiakasportaalin tarjousnäkymä" },
  { key: "tuotanto", tab: "Tuotanto", title: "Tuotantoon vasta, kun hyväksynnät ovat kunnossa",
    text: "Työmääräimet, konejonot, laatutarkastus, QR-tarrat ja pakkaus. Valmistustiedostojen vapautus on estetty, kunnes rakennesuunnittelija ja valmistustekninen tarkastaja ovat hyväksyneet mallin.",
    img: tuotanto, alt: "Tuotantotyön vapautusportti hyväksyntöineen" },
  { key: "whitelabel", tab: "Oma brändi", title: "Valmistajan omalla ilmeellä",
    text: "Logo, värit ja kielet valmistajan mukaan. Suunnittelijan voi upottaa valmistajan omalle verkkosivulle, ja tarjouspyynnöt tulevat suoraan myyntijonoon.",
    img: whitelabel, alt: "Suunnittelija valmistajan omalla brändillä" },
];

export default function Showcase() {
  const [active, setActive] = useState(0);
  const s = SHOTS[active];
  return (
    <div>
      <div role="tablist" aria-label="Ohjelman näkymät" className="flex gap-2 overflow-x-auto pb-2 -mx-1 px-1 [scrollbar-width:thin]">
        {SHOTS.map((x, i) => (
          <button key={x.key} role="tab" aria-selected={i === active} aria-controls="showcase-panel" id={`tab-${x.key}`}
            onClick={() => setActive(i)}
            className={`shrink-0 rounded-full px-4 py-2 text-sm font-medium transition-colors ${i === active ? "bg-[#14342a] text-white" : "bg-white text-[#14342a] ring-1 ring-[#14342a]/15 hover:ring-[#14342a]/40"}`}>
            {x.tab}
          </button>
        ))}
      </div>
      <div id="showcase-panel" role="tabpanel" aria-labelledby={`tab-${s.key}`} className="mt-6 grid gap-8 lg:grid-cols-[1fr_2fr] items-center">
        <div>
          <h3 className="font-display text-2xl sm:text-3xl text-[#14342a] leading-tight">{s.title}</h3>
          <p className="mt-4 text-[#3d4a45] leading-relaxed">{s.text}</p>
          <div className="mt-6 flex items-center gap-2 text-sm text-[#3d4a45]">
            <button onClick={() => setActive((active + SHOTS.length - 1) % SHOTS.length)} aria-label="Edellinen näkymä"
              className="h-9 w-9 rounded-full ring-1 ring-[#14342a]/20 hover:bg-white">←</button>
            <button onClick={() => setActive((active + 1) % SHOTS.length)} aria-label="Seuraava näkymä"
              className="h-9 w-9 rounded-full ring-1 ring-[#14342a]/20 hover:bg-white">→</button>
            <span className="ml-2 tabular-nums">{active + 1} / {SHOTS.length}</span>
          </div>
        </div>
        <BrowserFrame>
          <Image key={s.key} src={s.img} alt={s.alt} sizes="(min-width: 1024px) 60vw, 100vw" className="w-full h-auto animate-[fadein_.35s_ease]" placeholder="blur" />
        </BrowserFrame>
      </div>
    </div>
  );
}

export function BrowserFrame({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={`rounded-xl overflow-hidden bg-white shadow-[0_30px_80px_-20px_rgba(10,30,24,.45)] ring-1 ring-black/10 ${className}`}>
      <div className="flex items-center gap-1.5 px-3 h-7 bg-[#eceae4] border-b border-black/5">
        <span className="h-2.5 w-2.5 rounded-full bg-[#e0645c]" />
        <span className="h-2.5 w-2.5 rounded-full bg-[#e2b448]" />
        <span className="h-2.5 w-2.5 rounded-full bg-[#5fb35a]" />
      </div>
      {children}
    </div>
  );
}
