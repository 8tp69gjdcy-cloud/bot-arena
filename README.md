# bot-arena

To trading-bots konkurrerer mod hinanden med hver 100.000 USD i **falske penge** på Alpacas paper trading.

| Bot | Strategi |
|---|---|
| **A – Momentum** | Ejer de 5 aktier, der er steget mest de sidste ~3 måneder (seneste uge springes over). |
| **B – Kontrarianer** | Ejer de 5 aktier, der er faldet mest de seneste 3 handelsdage, men kun hvis de ligger over deres 200-dages gennemsnit. |

Begge vælger fra de samme 25 store amerikanske aktier, investerer 95 % i lige store dele og rebalancerer én gang hver hverdag.

## Sådan kører det

- **Kør bots** (`.github/workflows/trade.yml`): hver hverdag kl. 15:47 UTC. Handler og gemmer formuen i `docs/data/history.json`.
- **Backtest** (`backtest.yml`): hver lørdag, eller manuelt under *Actions*. Gemmer i `docs/data/backtest.json`.
- **Tjek forbindelse** (`check.yml`): logger ind på begge konti uden at handle.
- **Dashboard**: `docs/index.html`, hostet med GitHub Pages.

Koden kan kun tale med `paper-api.alpaca.markets` og stopper, hvis kontonummeret ikke er en papirkonto (starter med `PA`).

Nøglerne ligger som repository secrets: `ALPACA_A_KEY`, `ALPACA_A_SECRET`, `ALPACA_B_KEY` og `ALPACA_B_SECRET`.
