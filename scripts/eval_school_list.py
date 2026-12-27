"""
Benchmark the school list builder against two independent counselors' gold lists.

Runs every profile in docs/counseling/PROFILES.json through backend/school_list.py (local database, no AI) and
compares with docs/counseling/gold/counselor_a.json and counselor_b.json:
  (a) category agreement on the consensus set (schools both experts rated with the same category; the tool
      places each one with the same rules it uses for lists; a long shot counts as "unrealistic");
  (b) overlap of the tool's suggested list with each expert's 12 recommendations and with their union;
  (c) suggested schools that both experts call unrealistic (must be 0);
  (d) affordability rule violations (must be 0);
  (e) balance of each list (reach / match / likely counts).

Usage (from the repo root, local PostgreSQL):
    DATABASE_URL=postgresql:///collegecopilot python scripts/eval_school_list.py [--markdown out.md] [--profile P01]
"""

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import school_list  # noqa: E402

CAT = {"reach": "reach", "match": "match", "safety": "likely"}
BAR = {"a": 0.85, "b": 0.70}


def tool_profile(p: dict) -> dict:
    keys = ("sat", "act", "gpa_unweighted", "gpa_weighted", "rigor", "test_optional_intent", "family_income",
            "full_pay", "budget", "home_state", "home_zip", "size_pref", "size_mode", "setting_pref",
            "max_distance_miles", "states", "state_mode", "ownership_pref", "ed_willing", "first_gen",
            "pell_eligible", "intended_major")
    return {k: p.get(k) for k in keys if p.get(k) is not None}


def tool_category(item: dict) -> str | None:
    if item.get("category") is None:
        return None
    return "unrealistic" if item.get("long_shot") else CAT[item["category"]]


def affordability_violations(result: dict, prof: dict) -> list[str]:
    """Rules of LIST_METHOD.md section 5, checked on the output only."""
    out = []
    budget = prof.get("budget")
    no_income = prof.get("family_income") is None and not prof.get("full_pay")
    shown = [s for c in school_list.CATEGORIES for s in result[c]]
    over_full = 0
    for s in shown:
        text = " ".join(s["reasons"])
        if "Within your budget" in text and s["net_price_basis"] not in ("income", "cost_of_attendance", "range"):
            out.append(f"{s['name']}: 'within your budget' on basis {s['net_price_basis']}")
        if budget is None or s.get("net_price") is None:
            if budget is not None and s.get("net_price") is None and s["category"] != "reach":
                out.append(f"{s['name']}: unknown price outside reach")
            continue
        over = s["budget_fit"] == "over"
        basis = s["net_price_basis"]
        if over and basis == "range" and s["category"] == "safety":
            out.append(f"{s['name']}: likely school over budget on the aid range")
        if over and basis not in ("full_price_no_income", "average_fallback", "range"):
            out.append(f"{s['name']}: over budget with a certain price ({s['net_price']} > {budget}, {basis})")
        if over and basis == "average_fallback" and s["category"] != "reach":
            out.append(f"{s['name']}: over budget on an average estimate outside reach")
        if over and basis == "full_price_no_income" and not no_income:
            out.append(f"{s['name']}: full-price basis although income is known")
        if over and s["category"] == "safety":
            out.append(f"{s['name']}: likely school over budget")
        over_full += over
    if over_full > len(shown) // 2:
        out.append(f"{over_full} of {len(shown)} schools over budget at full price (max half)")
    if budget is not None and result.get("financial_safety_available") \
            and not any(s.get("financial_safety") for s in result["safety"]):
        out.append("no financial safety among likely schools although one qualifies")
    if budget is not None and not result.get("financial_safety_available") \
            and not any("certain to fit your budget" in n for n in result["notes"]):
        out.append("no financial safety and no note saying so")
    return out


def run(profile_ids: list[str] | None = None) -> dict:
    root = ROOT / "docs" / "counseling"
    profiles = json.loads((root / "PROFILES.json").read_text())["profiles"]
    gold_a = json.loads((root / "gold" / "counselor_a.json").read_text())
    gold_b = json.loads((root / "gold" / "counselor_b.json").read_text())
    rows = []
    totals = Counter()
    confusion = Counter()
    times = []
    for p in profiles:
        if profile_ids and p["id"] not in profile_ids:
            continue
        prof = tool_profile(p)
        a, b = gold_a[p["id"]], gold_b[p["id"]]
        rec_a = {r["unitid"] for r in a["recommended"]}
        rec_b = {r["unitid"] for r in b["recommended"]}
        rated_a = {r["unitid"]: r["category"] for r in a["rated"]}
        rated_b = {r["unitid"]: r["category"] for r in b["rated"]}
        consensus = {u: rated_a[u] for u in rated_a.keys() & rated_b.keys() if rated_a[u] == rated_b[u]}
        both_unrealistic = {u for u, c in consensus.items() if c == "unrealistic"}

        start = time.perf_counter()
        result = school_list.build_school_list(prof, 5)
        times.append(time.perf_counter() - start)
        shown = [s for c in school_list.CATEGORIES for s in result[c]]
        ids = [s["id"] for s in shown]
        placed = {s["id"]: tool_category(s) for s in school_list.schools_for_ids(list(consensus), prof)}

        every = {s["id"]: tool_category(s) for s in school_list.schools_for_ids(list(rated_a.keys() | rated_b.keys()),
                                                                              prof)}
        for name, rated in (("a", rated_a), ("b", rated_b)):
            for u, c in rated.items():
                if every.get(u) is not None:
                    totals[f"vs_{name}_n"] += 1
                    totals[f"vs_{name}_ok"] += every[u] == c
        joint = rated_a.keys() & rated_b.keys()
        totals["ab_n"] += len(joint)
        totals["ab_ok"] += sum(1 for u in joint if rated_a[u] == rated_b[u])
        agree = sum(1 for u, c in consensus.items() if placed.get(u) == c)
        n_placed = sum(1 for u in consensus if placed.get(u) is not None)
        for u, c in consensus.items():
            if placed.get(u) is not None:
                confusion[(c, placed[u])] += 1
        in_list = [s for s in shown if s["id"] in consensus]
        list_agree = sum(1 for s in in_list if tool_category(s) == consensus[s["id"]])
        row = {
            "id": p["id"], "label": p["label"], "n": len(ids),
            "balance": {c: len(result[c]) for c in school_list.CATEGORIES},
            "consensus": len(consensus), "placed": n_placed, "agree": agree,
            "in_list_consensus": len(in_list), "in_list_agree": list_agree,
            "overlap_a": len(set(ids) & rec_a), "overlap_b": len(set(ids) & rec_b),
            "overlap_union": len(set(ids) & (rec_a | rec_b)),
            "unrealistic": [s["name"] for s in shown if s["id"] in both_unrealistic],
            "afford": affordability_violations(result, prof),
            "schools": [(s["name"], CAT[s["category"]], s["id"] in (rec_a | rec_b)) for s in shown],
            "disagree": [(u, c, placed.get(u)) for u, c in consensus.items()
                         if placed.get(u) is not None and placed.get(u) != c],
        }
        rows.append(row)
        for k in ("n", "consensus", "placed", "agree", "in_list_consensus", "in_list_agree", "overlap_a",
                  "overlap_b", "overlap_union"):
            totals[k] += row[k]
        totals["unrealistic"] += len(row["unrealistic"])
        totals["afford"] += len(row["afford"])
    summary = {
        "a_agreement": totals["agree"] / max(totals["placed"], 1),
        "a_in_list_agreement": totals["in_list_agree"] / max(totals["in_list_consensus"], 1),
        "a_coverage": totals["placed"] / max(totals["consensus"], 1),
        "b_overlap_a": totals["overlap_a"] / max(totals["n"], 1),
        "b_overlap_b": totals["overlap_b"] / max(totals["n"], 1),
        "b_overlap_union": totals["overlap_union"] / max(totals["n"], 1),
        "c_unrealistic": totals["unrealistic"], "d_afford": totals["afford"],
        "tool_vs_a": totals["vs_a_ok"] / max(totals["vs_a_n"], 1),
        "tool_vs_b": totals["vs_b_ok"] / max(totals["vs_b_n"], 1),
        "a_vs_b": totals["ab_ok"] / max(totals["ab_n"], 1),
        "list_size_avg": totals["n"] / max(len(rows), 1),
        "max_seconds": max(times) if times else 0, "avg_seconds": sum(times) / max(len(times), 1),
        "confusion": {f"{k[0]}->{k[1]}": v for k, v in sorted(confusion.items())},
    }
    summary["bar_met"] = (summary["a_agreement"] >= BAR["a"] and summary["b_overlap_union"] >= BAR["b"]
                          and summary["c_unrealistic"] == 0 and summary["d_afford"] == 0)
    return {"summary": summary, "profiles": rows, "totals": dict(totals)}


def markdown(report: dict) -> str:
    s = report["summary"]
    t = report["totals"]
    lines = [
        "| Measure | Result | Release bar |", "|---|---|---|",
        f"| (a) Category agreement on the consensus set | {s['a_agreement']:.1%} ({t['agree']}/{t['placed']} placed; "
        f"{s['a_coverage']:.0%} of {t['consensus']} consensus schools placeable) | at least 85% |",
        f"| (a') Same, only schools on the tool's lists | {s['a_in_list_agreement']:.1%} "
        f"({t['in_list_agree']}/{t['in_list_consensus']}) | (info) |",
        f"| Agreement with each counselor on all their ratings | A {s['tool_vs_a']:.1%}, B {s['tool_vs_b']:.1%} "
        f"(the two counselors agree with each other on {s['a_vs_b']:.1%}) | (info) |",
        f"| (b) Overlap with counselor A | {s['b_overlap_a']:.1%} | (info) |",
        f"| (b) Overlap with counselor B | {s['b_overlap_b']:.1%} | (info) |",
        f"| (b) Overlap with either counselor (union) | {s['b_overlap_union']:.1%} | at least 70% |",
        f"| (c) Suggested schools both experts call unrealistic | {s['c_unrealistic']} | 0 |",
        f"| (d) Affordability rule violations | {s['d_afford']} | 0 |",
        f"| Average list size | {s['list_size_avg']:.1f} | 12 |",
        f"| Build time per list | avg {s['avg_seconds'] * 1000:.0f} ms, max {s['max_seconds'] * 1000:.0f} ms | "
        "under 1 s |",
        "", "Confusion on the consensus set (experts -> tool): "
        + ", ".join(f"{k} {v}" for k, v in s["confusion"].items()), "",
        "| Profile | Reach/Match/Likely | Agreement (consensus) | Overlap A / B / union | Unrealistic | "
        "Affordability |", "|---|---|---|---|---|---|",
    ]
    for r in report["profiles"]:
        bal = r["balance"]
        lines.append(f"| {r['id']} {r['label']} | {bal['reach']}/{bal['match']}/{bal['safety']} | "
                     f"{r['agree']}/{r['placed']} | {r['overlap_a']} / {r['overlap_b']} / {r['overlap_union']} of "
                     f"{r['n']} | {len(r['unrealistic'])} | {len(r['afford'])} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--profile", action="append")
    parser.add_argument("--markdown")
    parser.add_argument("--json")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    report = run(args.profile)
    if args.verbose:
        for r in report["profiles"]:
            print(r["id"], r["balance"], f"agree {r['agree']}/{r['placed']}", f"union {r['overlap_union']}/{r['n']}",
                  r["unrealistic"], r["afford"])
            for name, cat, hit in r["schools"]:
                print("   ", "*" if hit else " ", cat, name)
    print(markdown(report))
    if args.markdown:
        Path(args.markdown).write_text(markdown(report) + "\n")
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1, default=str))


if __name__ == "__main__":
    main()
