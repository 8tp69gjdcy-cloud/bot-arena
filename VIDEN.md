# Hvad ved vi om teknisk analyse?

## Det siger forskningen

- **Grafmønstre kan rumme information.** Lo, Mamaysky og Wang (2000) lod en computer finde mønstre som dobbeltbund i amerikanske aktier fra 1962 til 1996. Flere af dem ændrede fordelingen af afkastet bagefter. Det er ikke det samme som, at man tjener penge på dem. [Artikel](https://www.nber.org/papers/w7613)
- **Trendregler virkede bedre før i tiden.** Szakmary og Lancaster fandt gevinst ved at følge trends i enkelte amerikanske aktier frem til 2007, men ikke efter. [Artikel](https://law-journals-books.vlex.com/vid/trendfollowing-trading-strategies-in-855656210)
- **Mange regler falder fra hinanden på nye data.** Et studie af 6.406 tekniske regler over op til 66 år fandt, at fordelen svandt over tid og var meget følsom over for handelsomkostninger. [Artikel](https://link.springer.com/article/10.1007/s11408-023-00433-2)
- **Korte dyk i en optrend.** Larry Connors' RSI(2)-regel køber kun over 200-dages snittet. Hans egne tests så gode ud, men de var uden handelsomkostninger. [Gennemgang](https://cxoadvisory.com/technical-trading/a-few-notes-on-short-term-trading-strategies-that-work)

## Det brugte vi det til

- Begge bots køber kun over 200-dages snittet.
- Ét signal er aldrig nok. Der skal en udløser og bekræftelser til.
- Tab holdes små, og gevinster får lov at løbe.
- Testen regner med 0,05 % i omkostning pr. handel og køber først dagen efter signalet.

## Det viste vores egne tests

| 13/1 2017 - 24/12 2026 | Trendjægeren | Vendejægeren | S&P 500 |
|---|---|---|---|
| Uden læring og makro | +179 % | +270 % | |
| Med læring og makro | +141 % | +513 % | +279 % |
| Største fald undervejs (med) | -15,0 % | -23,8 % | -33,8 % |

- **Læring uden beviskrav gjorde begge bots dårligere.** De jagede tilfældigheder. Med et krav om t-værdi over 2 hjalp det Vendejægeren.
- **Trendjægeren fandt ingen sikre lærdomme.** Den handler for sjældent. Karantæne og makrobremse kostede den lidt afkast.
- **Vendejægerens tal er meget følsomt.** Små ændringer i læringen flyttede det fra +97 % til +513 %. Regn ikke med, at det gentager sig.
- De enkelte signaler gav stort set det samme som en tilfældig dag. Pengene kommer mest af at skære tab af og lade gevinster løbe.

## Forbehold

- De 50 aktier er valgt, fordi de er store i dag. Tabere mangler på listen, og det pynter på fortiden.
- Cirka 150 varianter blev prøvet, de fleste på 2014-2018. Når man prøver mange, ser den bedste altid lidt for god ud.
- Reglerne blev valgt med øje for begge perioder. Den eneste helt ærlige prøve er sæson 2.
- Botterne justerer selv vægten af deres signaler. Grundstrategien ændres kun af et menneske.
