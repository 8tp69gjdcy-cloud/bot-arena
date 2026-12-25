# Bot Arena

To trading-bots dyster mod hinanden på **teknisk analyse** med falske penge (Alpaca paper trading).
Dashboard: https://8tp69gjdcy-cloud.github.io/bot-arena/

| Bot | Idé |
|---|---|
| **A, Trendjægeren** | Køber aktier i optrend, når de bryder ud, og rider med på et glidende stop. |
| **B, Vendejægeren** | Køber, når grafen viser, at et dyk er vendt: lysestager, dobbeltbund, RSI-divergens og støtte. |

- **[REGLER.md](REGLER.md)**: opgaven, de fælles regler og hver bots strategi
- **[VIDEN.md](VIDEN.md)**: hvad forskningen siger om teknisk analyse, og hvad vores egne tests viste

## Sådan hænger det sammen

| Fil | Gør |
|---|---|
| `bots/indicators.py` | Indikatorer og mønstre: snit, RSI, MACD, ADX, ATR, Bollinger, lysestager, støtte, dobbeltbund, divergens |
| `bots/strategies.py` | De to bots: hvornår de køber og sælger |
| `bots/engine.py` | Fælles regler for risiko og størrelse. Samme kode live og i test |
| `bots/scan.py` | Finder de 300 mest handlede aktier |
| `bots/learn.py` | Læring af egne og historiske handler |
| `bots/macro.py` | Medvind eller modvind i økonomien |
| `bots/report.py` | Ugerapport fra hver bot |
| `bots/bundle.py` | Samler data til dashboardet i Claude |
| `bots/run.py` | Den daglige kørsel. `--plan` viser planen uden at handle, `--check` tjekker forbindelsen |
| `bots/backtest.py` | Test på historiske kurser |
| `docs/` | Dashboardet og dets data |

## Hvornår kører det

- **Kør bots:** hver time på hverdage, mens børsen er åben (kl. xx:47). GitHub kan være forsinket.
- **Backtest, læring og rapporter:** lørdag morgen, eller manuelt under *Actions*. Handler ikke.

Koden kan kun tale med `paper-api.alpaca.markets` og stopper, hvis kontoen ikke er en papirkonto.
Nøglerne ligger som repository secrets: `ALPACA_A_KEY`, `ALPACA_A_SECRET`, `ALPACA_B_KEY`, `ALPACA_B_SECRET`.
