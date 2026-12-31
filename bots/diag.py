import time
from alpaca import *
import alpaca
api=Alpaca("ALPACA_A_KEY","ALPACA_A_SECRET")
A="AAPL,MSFT,NVDA,AMD,JPM,XOM,PFE,KO,WMT,CAT"
for tf,syms,st in [("30Min",A,"2026-12-28"),("30Min","AAPL","2026-11-20"),("30Min",A,"2026-11-20"),("15Min",A,"2026-11-20"),("1Hour",A,"2026-11-20"),("30Min",A,"2025-12-01")]:
    tok=None;t0=time.time()
    for i in range(6):
        q={"symbols":syms,"timeframe":tf,"start":st+"T14:30:00Z","end":"2026-12-30T21:00:00Z","adjustment":"all","feed":"sip","limit":10000}
        if tok:q["page_token"]=tok
        t=time.time();r=api.s.get(DATA_URL+"/v2/stocks/bars",params=q,timeout=60)
        d=r.json();b=d.get("bars") or {}
        print(tf,syms[:9],st,i,r.status_code,"rækker",sum(map(len,b.values())),"aktier",len(b),"%.2fs"%(time.time()-t),"limit",r.headers.get("X-RateLimit-Remaining"),r.headers.get("X-RateLimit-Limit"),flush=True)
        tok=d.get("next_page_token")
        if not tok:break
