# Opgaven og reglerne

## Opgaven

To bots dyster mod hinanden. De har samme regler og samme 50 aktier og må kun bruge kursgrafen.
**Den, der tjener flest procent i en kalendermåned, vinder måneden.** Stillingen måles fra sæsonens start,
så det er lige meget, at kontoerne ikke er præcis lige store. S&P 500 vises ved siden af som målestok.

## Fælles regler (`bots/engine.py`)

1. Kun falske penge på Alpacas papirkonti.
2. Kun tekniske signaler fra kurs og volumen må udløse køb og salg. Sektorens styrke må kun tælle med i rangeringen.
3. Samme 50 store amerikanske aktier til begge.
4. Højst 8 aktier ad gangen og højst 20 % af formuen i hver.
5. Højst 1,5 % af formuen må stå på spil pr. handel, målt fra købskurs til stop. Kurser kan springe forbi stoppet, så tabet kan blive større.
6. Falder en bot mere end 10 % fra sin top, halveres risikoen, til den er tilbage.
7. Ingen lånte penge og ingen væddemål på fald. Mindst 3 % i kontanter, når der købes.
8. Én beslutning pr. handelsdag, ud fra gårsdagens færdige kurser. Stop tjekkes derfor én gang om dagen.
9. **Makro** vælger aldrig aktier. I modvind må der højst investeres 60 %, medmindre botten selv har klaret sig godt i den slags marked.
10. **Læring** sker automatisk inden for faste rammer (se nedenfor).
11. Grundstrategien og reglerne her ændres kun af et menneske. Sker det, starter en ny sæson.

## Sådan lærer de (`bots/learn.py`)

- Hver dag følges alle bottens opskrifter fra de sidste to år til dørs: hvor mange R gav de? Egne handler tæller tredobbelt.
- Et signal dømmes først efter 40 tilfælde og kun ved en t-værdi over 2. Så får det ekstra vægt (1,5), halv vægt (0,5) eller pause (0).
- En aktie, der har givet tab to gange i træk, får 40 handelsdages karantæne.
- Hver lørdag skriver hver bot en rapport (`bots/report.py`): sådan gik det, mine fejl, det har jeg lært, sådan bliver jeg bedre. En bot, der er mere end 5 procentpoint bag S&P 500 efter 30 handler, beder om en ny strategi.

## Makro (`bots/macro.py`)

Syv ja/nej-tjek: markedets trend, bredde, kredit, frygt (VIX), renter, arbejdsløshed og inflation.
Medvind er 5 eller flere af 7, modvind er 2 eller færre. Tallene bruges først fra den dag, de var offentlige.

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
