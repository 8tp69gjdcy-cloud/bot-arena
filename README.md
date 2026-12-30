# Bot Arena

15 handelsstrategier dyster mod hinanden og mod S&P 500. Hver har 10.000 USD i falske penge.
Dashboard: https://8tp69gjdcy-cloud.github.io/bot-arena/

- **[REGLER.md](REGLER.md)**: opgaven, reglerne og de 15 strategier
- **[VIDEN.md](VIDEN.md)**: resultatet af testen på fortiden

Regnskaberne er virtuelle: botterne sender ingen ordrer til en børs. De handler på papiret til de rigtige kurser fra Alpaca.

| Fil | Gør |
|---|---|
| `bots/strategies.py` | De 15 strategier |
| `bots/book.py` | Regnskabet: køb, salg, omkostninger og renter. Samme kode i test og dagligt |
| `bots/data.py`, `scan.py`, `fred.py`, `alpaca.py` | Kurser, aktielister og økonomiske tal |
| `bots/run.py` | Den daglige kørsel, cirka hver time mens børsen er åben |
| `bots/learn.py` | Hvornår en bot må skifte version |
| `bots/backtest.py` | Test på fortiden, hver lørdag |
| `bots/report.py` | Ugerapporterne |
| `bots/bundle.py` | Samler data til siden i Claude |

Nøglerne `ALPACA_A_KEY` og `ALPACA_A_SECRET` ligger som repository secrets og bruges kun til at hente kurser.
