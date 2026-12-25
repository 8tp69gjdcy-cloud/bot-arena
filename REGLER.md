# Opgaven og reglerne

## Opgaven

To bots dyster mod hinanden. De har samme regler og vælger kun aktier ud fra kursgrafen.
**Den, der tjener flest procent i en kalendermåned, vinder måneden.** Stillingen måles fra sæsonens start,
så det er lige meget, at kontoerne ikke er præcis lige store. S&P 500 vises ved siden af som målestok.

## Fælles regler (`bots/engine.py`)

1. Sæson 2 kører med falske penge på Alpacas papirkonti.
2. Kun tekniske signaler fra kurs og volumen må udløse handler. Sektorens styrke må kun tælle med i rangeringen.
3. Kernen er 50 store amerikanske aktier. Botterne leder også blandt de 300 mest handlede på børsen. Finder de noget med ekstra stærke signaler dér, må det fylde højst 2 af de 8 pladser.
4. Højst 8 aktier ad gangen og højst 20 % af formuen i hver.
5. De må låne penge. Med 8 fulde pladser er der 160 % af formuen på spil.
6. De må shorte, altså tjene på fald. De gør det kun, når deres short-signaler har tjent penge i snit de sidste to år.
7. Falder en bot mere end 25 % fra sin top, halveres nye handler, til den er tilbage.
8. De ser på markedet hver time, mens børsen er åben, men køber og sælger ikke samme aktie frem og tilbage samme dag.
9. Makro vælger aldrig aktier. I modvind må højst 60 % stå i køb, medmindre botten selv har klaret sig godt i den slags marked. Short er ikke begrænset.
10. Botterne lærer selv: signaler vejer mere, mindre eller nul, når beviset er stærkt. En aktie, der har givet tab to gange i træk, får 40 handelsdages karantæne.
11. Grundstrategien og reglerne her ændres kun af et menneske. Sker det, starter en ny sæson.

## Sådan lærer de (`bots/learn.py`)

- Hver dag følges alle bottens opskrifter fra de sidste to år til dørs: hvor mange R gav de? Egne handler tæller tredobbelt.
- Et signal dømmes først efter 40 tilfælde og kun ved en t-værdi over 2. Så får det ekstra vægt (1,5), halv vægt (0,5) eller pause (0).
- En aktie, der har givet tab to gange i træk, får 40 handelsdages karantæne.
- Hver lørdag skriver hver bot en rapport (`bots/report.py`): sådan gik det, mine fejl, det har jeg lært, sådan bliver jeg bedre. En bot, der er mere end 5 procentpoint bag S&P 500 efter 30 handler, beder om en ny strategi.

- Køb og short læres hver for sig. Taber den ene side i snit over to år, holder den pause.

## Makro (`bots/macro.py`)

Syv ja/nej-tjek: markedets trend, bredde, kredit, frygt (VIX), renter, arbejdsløshed og inflation.
Medvind er 5 eller flere af 7, modvind er 2 eller færre. Tallene bruges først fra den dag, de var offentlige.

Alle regler for A og B er skrevet for køb. Short er det samme på en spejlvendt graf.
Uden for kernen kræves ét signal mere.

## A, Trendjægeren

- **Skal være opfyldt:** kurs > 50-dages snit > 200-dages snit
- **Udløser (mindst 1):** brud over 55-dages top · 20-dages top efter smalle Bollinger-bånd · MACD krydser op over nul
- **Bekræftelse (mindst 3 af 5):** ADX over 20 med købepres · positiv MACD · volumen over 1,2 gange normalen · RSI 50-75 · inden for 5 % af 52-ugers top
- **Valg:** stærkeste aktie de sidste 6 måneder først, vægtet med det lærte
- **Salg:** lukkekurs 5 ATR under den højeste lukkekurs siden købet

## B, Vendejægeren

- **Skal være opfyldt:** kurs over 200-dages snit, og dagen lukker i plus
- **Udløser (mindst 1):** hammer, bullish engulfing eller morgenstjerne · tilbage over nederste Bollinger-bånd · RSI-divergens · dobbeltbund med brud over halsen
- **Mindst 2 signaler i alt.** Også RSI(2) under 10, RSI(14) under 40, støtte testet før og høj volumen tæller
- **Valg:** flest signaler først, vægtet med det lærte
- **Salg:** lukker under stoppet (under dykkets bund, mindst 1,5 ATR) · under 20-dages snit efter 20 dage
- Stoppet flyttes op til købskursen, når handlen er 2 ATR i plus

## Sæsoner

- **Sæson 1** (14.-24. december 2026): Momentum mod Kontrarianer. Afsluttet.
- **Sæson 2** (fra første handelsdag efter jul 2026): Trendjægeren mod Vendejægeren. De gamle aktier sælges den første dag.
