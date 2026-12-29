"""NOVARYS — French Company Verifier (SIREN/SIRET), Apify Actor entry point."""
from __future__ import annotations

import asyncio
import json
import os
import sys

from apify import Actor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine as E  # noqa: E402

EVENT_COMPANY = "company-verified"
MAX_ENTRIES = 1000
MAX_BODACC_PAGES = 10


def normalize_entries(inp: dict) -> list:
    entries = []
    for key in ("companies", "queries"):
        v = inp.get(key)
        if isinstance(v, list):
            entries.extend(v)
        elif isinstance(v, str) and v.strip():
            entries.extend([x.strip() for x in v.replace(";", "\n").replace(",", "\n").splitlines() if x.strip()])
    for key in ("sirens", "sirets"):
        v = inp.get(key)
        if isinstance(v, list):
            entries.extend(v)
    for key in ("companyNames", "names"):
        v = inp.get(key)
        if isinstance(v, list):
            entries.extend(v)
    return entries


def parse_entry(item) -> tuple[dict, dict]:
    """Return (classification, claims)."""
    if isinstance(item, dict):
        claims = item.get("claims") or {}
        if not isinstance(claims, dict):
            claims = {"_invalid_claims": claims}
        for k in ("siren", "siret", "name", "query", "company"):
            if item.get(k) not in (None, ""):
                return E.classify_query(item.get(k) if isinstance(item.get(k), str) else str(item.get(k))), claims
        return {"kind": "invalid", "value": item, "error": "Object entry needs a 'siren', 'siret' or 'name' field."}, claims
    return E.classify_query(item), {}


def base_record(item, cls: dict) -> dict:
    return {"input": item if not isinstance(item, dict) else {k: v for k, v in item.items()},
            "input_type": cls.get("kind"), "result": None}


def fetch_bodacc(fetcher: E.Fetcher, siren: str) -> tuple[list[dict], list[dict], list[tuple[str, dict]]]:
    sources, raws, annonces = [], [], []
    offset, page, total = 0, 1, 0
    while page <= MAX_BODACC_PAGES:
        src = fetcher.get(E.bodacc_url(siren, offset))
        sid = f"bodacc-{siren}-p{page}"
        sources.append(E.source_meta(sid, "BODACC — annonces commerciales (DILA, open data)", src))
        raws.append((sid, src))
        d = E.parse_json(src)
        total = d.get("total_count", 0) or 0
        for a in d.get("results", []) or []:
            if siren in [E.digits(x) for x in (a.get("registre") or [])]:
                annonces.append(a)
        offset += 100
        if offset >= total:
            break
        page += 1
    annonces.sort(key=lambda a: (a.get("dateparution") or "", a.get("id") or ""), reverse=True)
    return annonces, sources, raws


def process_entry(item, fetcher: E.Fetcher, include_bodacc: bool, include_raw: bool) -> tuple[dict, bool]:
    cls, claims = parse_entry(item)
    rec = base_record(item, cls)
    rec["retrieved_at"] = E.now_utc()
    if cls["kind"] == "invalid":
        rec.update(result="invalid_input", error=cls["error"], charged=False)
        return rec, False

    sources, raws = [], []
    candidates = None
    try:
        if cls["kind"] in ("siren", "siret"):
            siren = cls["siren"]
            src = fetcher.get(E.recherche_by_siren_url(siren))
        else:
            src = fetcher.get(E.recherche_by_name_url(cls["value"], 5))
        sid = "recherche-entreprises"
        meta = E.source_meta(sid, "API Recherche d'entreprises (DINUM) — Sirene + RNE", src)
        sources.append(meta)
        raws.append((sid, src))
        payload = E.parse_json(src) if src["status"] == 200 else {"results": []}
        if cls["kind"] in ("siren", "siret"):
            company = E.pick_company(payload, siren)
        else:
            results = payload.get("results") or []
            company = results[0] if results else None
            exact = [r for r in results if E.norm(r.get("nom_complet")) == E.norm(cls["value"]) or E.norm(r.get("nom_raison_sociale")) == E.norm(cls["value"])]
            if exact:
                company = exact[0]
            candidates = [{"name": r.get("nom_complet"), "siren": r.get("siren"), "status": {"A": "active", "C": "closed"}.get(r.get("etat_administratif")),
                           "city": (r.get("siege") or {}).get("libelle_commune"), "exact_name_match": r in exact} for r in results]
            siren = company.get("siren") if company else None
        if company is None:
            rec.update(result="not_found", error="No company found in the official register for this input.", sources=sources, charged=False)
            if candidates is not None:
                rec["name_candidates"] = candidates
            return rec, False

        events, bodacc_meta = None, None
        annonces = []
        if include_bodacc:
            try:
                annonces, bsrcs, braws = fetch_bodacc(fetcher, company["siren"])
                sources.extend(bsrcs)
                raws.extend(braws)
                events = E.bodacc_events(annonces)
                bodacc_meta = bsrcs[0] if bsrcs else None
            except E.SourceError as ex:
                rec["bodacc_error"] = str(ex)

        retrieved = sources[0]["retrieved_at"]
        rec["retrieved_at"] = retrieved
        rec["result"] = "found"
        rec["identity"] = E.identity_view(company, cls.get("siret"))
        if candidates is not None:
            rec["name_match"] = {"query": cls["value"], "matched_siren": company.get("siren"),
                                 "exact_name_match": any(c["exact_name_match"] and c["siren"] == company.get("siren") for c in candidates),
                                 "candidates": candidates}
        if include_bodacc and events is not None:
            counts = {}
            for ev in events:
                counts[ev["category"]] = counts.get(ev["category"], 0) + 1
            rec["bodacc"] = {"announcements_total": len(events), "by_category": counts, "events": events}
        elif include_bodacc:
            rec["bodacc"] = None
        rec["risk_flags"] = E.risk_flags(company, events, retrieved)
        rec["risk_level"] = ("high" if any(f["severity"] == "high" for f in rec["risk_flags"])
                             else "medium" if any(f["severity"] == "medium" for f in rec["risk_flags"]) else "low")

        checks = []
        if "_invalid_claims" in claims:
            checks.append({"claim": "claims", "submitted": claims["_invalid_claims"], "status": "unverifiable", "evidence": [],
                           "rule": "'claims' must be an object such as {\"legal_form\": \"SAS\"}."})
        for k, v in claims.items():
            if k == "_invalid_claims":
                continue
            checks.append(E.verify_claim(k, v, company, meta, events, bodacc_meta))
        if claims:
            summary = {s: sum(1 for c in checks if c["status"] == s) for s in ("verified", "partial", "contradicted", "unverifiable")}
            summary["total"] = len(checks)
            rec["claims_verification"] = checks
            rec["claims_summary"] = summary
            rec["all_claims_verified"] = summary["verified"] == summary["total"] and summary["total"] > 0
        rec["sources"] = sources
        rec["proof"] = {
            "algorithm": "SHA-256",
            "method": "Each SHA-256 is computed on the exact bytes of the official response at retrieval time. Re-download the source URL and compare; registries are updated over time, so a later download may legitimately differ.",
            "nomenclatures": {
                "legal_forms": {k: E.NOMENCLATURES["legal_forms"][k] for k in ("source", "url", "sha256_source_file")},
                "naf": {k: E.NOMENCLATURES["naf"][k] for k in ("source", "url", "sha256_source_file")},
            },
        }
        if include_raw:
            raw = {}
            for sid_, s in raws:
                try:
                    raw[sid_] = E.redact_personal(json.loads(s["body"].decode("utf-8")))
                except Exception:
                    raw[sid_] = None
            rec["raw_sources"] = raw
            rec["raw_sources_note"] = "Managers' birth month/year removed. Because of this redaction, hashing raw_sources will not reproduce the published SHA-256, which covers the original bytes."
        rec["charged"] = True
        return rec, True
    except E.SourceError as ex:
        rec.update(result="source_error", error=f"Official source unavailable: {ex}", sources=sources, charged=False)
        return rec, False


async def main() -> None:
    async with Actor:
        inp = await Actor.get_input() or {}
        if not inp and not os.environ.get("APIFY_IS_AT_HOME"):
            # Compatibility with local `apify run` (CLI 1.15 stores the input under __CLI_INPUT).
            local = os.path.join(os.environ.get("APIFY_LOCAL_STORAGE_DIR", "storage"), "key_value_stores", "default")
            for fn in ("__CLI_INPUT.json", "__CLI_INPUT", "INPUT.json", "INPUT"):
                fp = os.path.join(local, fn)
                if os.path.exists(fp):
                    try:
                        inp = json.load(open(fp, encoding="utf-8")) or {}
                    except Exception:
                        inp = {}
                    if inp:
                        break
        entries = normalize_entries(inp)
        include_bodacc = inp.get("includeBodacc", True) is not False
        include_raw = inp.get("includeRawSources", False) is True
        max_companies = inp.get("maxCompanies")
        if not entries:
            await Actor.fail(status_message="No input: provide 'companies' as a list of SIREN, SIRET or company names.")
            return
        if len(entries) > MAX_ENTRIES:
            Actor.log.warning(f"{len(entries)} entries received; only the first {MAX_ENTRIES} are processed.")
            entries = entries[:MAX_ENTRIES]
        if isinstance(max_companies, int) and max_companies > 0:
            entries = entries[:max_companies]

        fetcher = E.Fetcher()
        stats = {"entries": len(entries), "found": 0, "not_found": 0, "invalid_input": 0, "source_error": 0,
                 "duplicates_skipped": 0, "charged_events": 0, "claims_checked": 0,
                 "claims": {"verified": 0, "partial": 0, "contradicted": 0, "unverifiable": 0}}
        seen = set()
        limit_reached = False
        for i, item in enumerate(entries, 1):
            key = json.dumps(item, sort_keys=True, ensure_ascii=False)
            if key in seen:
                stats["duplicates_skipped"] += 1
                continue
            seen.add(key)
            rec, chargeable = await asyncio.to_thread(process_entry, item, fetcher, include_bodacc, include_raw)
            stats[rec["result"]] = stats.get(rec["result"], 0) + 1
            for c in rec.get("claims_verification") or []:
                stats["claims_checked"] += 1
                stats["claims"][c["status"]] = stats["claims"].get(c["status"], 0) + 1
            if chargeable:
                res = await Actor.push_data(rec, charged_event_name=EVENT_COMPANY)
                stats["charged_events"] += 1
                if getattr(res, "event_charge_limit_reached", False):
                    limit_reached = True
            else:
                rec["charged"] = False
                await Actor.push_data(rec)
            label = (rec.get("identity") or {}).get("name") or str(item)[:60]
            Actor.log.info(f"[{i}/{len(entries)}] {rec['result']}: {label}")
            if limit_reached:
                Actor.log.warning("User spending limit reached; stopping.")
                break
        stats["http_calls"] = fetcher.calls
        stats["spending_limit_reached"] = limit_reached
        stats["generated_by"] = "NOVARYS French Company Verifier"
        await Actor.set_value("SUMMARY", stats)
        await Actor.set_status_message(
            f"{stats['found']} companies verified, {stats['not_found']} not found, {stats['invalid_input']} invalid inputs.")


if __name__ == "__main__":
    asyncio.run(main())
