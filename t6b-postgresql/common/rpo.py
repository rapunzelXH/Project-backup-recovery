# Owner: Personi 1
"""Llogaritja e RPO-se nga ledger-i i klientit dhe rreshtat e rikuperuar."""
from __future__ import annotations


def compute_rpo(acked: list[tuple[int, float]], recovered: list[int] | set[int],
                t_writer_start: float | None = None) -> dict:
    """acked: [(seq, t_ack)] sipas rendit; recovered: seq-et qe ekzistojne pas rikthimit."""
    rec = set(recovered)
    if not acked:
        return {"acked_tx": 0, "lost_tx": 0, "rpo_tx": 0, "rpo_s": 0.0, "holes": 0,
                "extra_tx": len(rec), "prefix_consistent": True}
    acked_seqs = [s for s, _ in acked]
    acked_set = set(acked_seqs)
    t_of = dict(acked)
    lost = [s for s in acked_seqs if s not in rec]
    recovered_acked = [s for s in acked_seqs if s in rec]
    last_ack_t = acked[-1][1]
    if not lost:
        rpo_s = 0.0
    elif recovered_acked:
        rpo_s = last_ack_t - t_of[max(recovered_acked)]
    else:  # asgje e rikuperuar nga dritarja e matjes
        base = t_writer_start if t_writer_start is not None else acked[0][1]
        rpo_s = last_ack_t - base
    max_rec = max(recovered_acked) if recovered_acked else 0
    holes = sum(1 for s in lost if s < max_rec)   # duhet 0: rikthimi duhet te jete prefiks
    return {
        "acked_tx": len(acked_seqs),
        "lost_tx": len(lost),
        "rpo_tx": len(lost),
        "rpo_s": round(rpo_s, 3),
        "holes": holes,
        "extra_tx": len(rec - acked_set),   # transaksione "ne fluturim" (commit pa ACK)
        "prefix_consistent": holes == 0,
    }
