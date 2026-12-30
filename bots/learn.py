"""Læring: hver bot har tre versioner af sin strategi, og alle tre bliver fulgt i skyggen.

Én gang om måneden må botten skifte til en anden version. Det kræver, at den har været bedre de sidste to år,
og at forskellen er for stor til at være tilfældig (t-værdi over 2). Ellers jager botten bare held."""
import numpy as np

WINDOW, PROOF = 504, 2.0


def compare(ret, now, end):
    """ret: daglige afkast [versioner x dage]. Forskel pr. år og t-værdi mod den version, der bruges nu."""
    w = ret[:, max(0, end - WINDOW):end]
    out = []
    for k in range(len(w)):
        d = w[k] - w[now]
        sd = d.std()
        out.append({"year": float((1 + w[k]).prod() ** (252 / max(w.shape[1], 1)) - 1), "t": float(d.mean() / sd * len(d) ** 0.5) if sd > 0 else 0.0})
    return out


def pick(ret, now, end):
    if end < WINDOW // 2:
        return now
    c = compare(ret, now, end)
    best = max(range(len(c)), key=lambda k: c[k]["t"])
    return best if c[best]["t"] > PROOF else now
