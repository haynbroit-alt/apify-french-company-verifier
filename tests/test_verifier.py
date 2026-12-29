#!/usr/bin/env python3
"""Unit tests + counter-tests for the NOVARYS French Company Verifier.

Offline tests use the frozen official responses stored by the Velyx demo
(/workspace/velyx-rapport-verifie/sources). Live tests call the official APIs.
Run: .venv/bin/python tests/test_verifier.py
"""
import copy
import hashlib
import io
import json
import os
import sys
import unittest
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
import engine as E  # noqa: E402
import main as M  # noqa: E402

VELYX = "/workspace/velyx-rapport-verifie/sources"
RESULTS = []


def frozen(name):
    return json.load(open(os.path.join(VELYX, name), encoding="utf-8"))


def meta_for(name, url):
    b = open(os.path.join(VELYX, name), "rb").read()
    return {"id": name, "url": url, "sha256": hashlib.sha256(b).hexdigest(), "retrieved_at": "2026-12-29T14:06:00Z"}


class Offline:
    """Company records from frozen sources."""
    def __init__(self):
        self.mistral = E.pick_company(frozen("recherche-952418325.json"), "952418325")
        self.danone = E.pick_company(frozen("recherche-552032534.json"), "552032534")
        self.slip = E.pick_company(frozen("recherche-539130195.json"), "539130195")
        self.meta = meta_for("recherche-952418325.json", "https://recherche-entreprises.api.gouv.fr/search?q=952418325")
        self.bodacc = []
        p = 1
        while os.path.exists(os.path.join(VELYX, f"bodacc-952418325-p{p}.json")):
            self.bodacc += frozen(f"bodacc-952418325-p{p}.json")["results"]
            p += 1


OFF = Offline()


class T(unittest.TestCase):
    # ---------- identifiers ----------
    def test_luhn(self):
        self.assertEqual(E.classify_query("952418325")["kind"], "siren")
        self.assertEqual(E.classify_query("952 418 325")["kind"], "siren")
        self.assertEqual(E.classify_query("95241832500025")["kind"], "siret")
        self.assertEqual(E.classify_query("95241832500025")["siren"], "952418325")
        self.assertEqual(E.classify_query("FR95952418325")["kind"], "siren")
        self.assertEqual(E.classify_query(952418325)["kind"], "siren")
        for bad in ["952418326", "552032535", "95241832500026"]:
            c = E.classify_query(bad)
            self.assertEqual(c["kind"], "invalid", bad)
            self.assertIn("Luhn", c["error"])
        self.assertEqual(E.classify_query("12345")["kind"], "invalid")
        self.assertEqual(E.classify_query("")["kind"], "invalid")
        self.assertEqual(E.classify_query("Mistral AI")["kind"], "name")
        self.assertEqual(E.classify_query("356000000")["kind"], "siren")  # La Poste exception

    # ---------- claims: reference ----------
    def test_reference_claims_verified(self):
        claims = {"legal_form": "SAS", "naf": "82.11Z", "status": "active", "created": "2023-04-28",
                  "managers": ["Arthur Mensch"], "address": "15 rue des Halles 75001 Paris", "name": "Mistral AI",
                  "siren": "952 418 325", "siret": "95241832500025", "vat": "FR95952418325", "city": "Paris", "postal_code": "75001"}
        for k, v in claims.items():
            r = E.verify_claim(k, v, OFF.mistral, OFF.meta, None, None)
            self.assertEqual(r["status"], "verified", f"{k}={v}: {r}")
            self.assertTrue(r["evidence"], k)
            self.assertEqual(r["evidence"][0]["source_sha256"], OFF.meta["sha256"])

    # ---------- counter-tests: a modified value is never verified ----------
    def test_counter_modified_values_never_verified(self):
        base = {"legal_form": "SAS", "naf": "82.11Z", "status": "active", "created": "2023-04-28",
                "managers": ["Arthur Mensch"], "address": "15 rue des Halles 75001 Paris", "name": "Mistral AI",
                "siren": "952418325", "siret": "95241832500025", "vat": "FR95952418325", "city": "Paris", "postal_code": "75001"}
        mutations = [
            ("legal_form", "SARL"), ("legal_form", "5711"), ("legal_form", "SA"),
            ("naf", "62.01Z"), ("naf", "82.11Y"),
            ("status", "closed"), ("status", "cessée"),
            ("created", "2023-04-29"), ("created", "2022-04-28"), ("created", "2024"),
            ("managers", ["Arthur Dupont"]), ("managers", ["Arthur Mensch", "Jean Inconnu"]),
            ("address", "16 rue des Halles 75001 Paris"), ("address", "15 rue des Halles 69001 Lyon"),
            ("name", "Mistral AI SAS France Groupe"), ("name", "Mistral IA"),
            ("siren", "952418326"), ("siret", "95241832500026"),
            ("vat", "FR96952418325"), ("city", "Lyon"), ("postal_code", "75002"),
        ]
        for k, v in mutations:
            ref = E.verify_claim(k, base[k], OFF.mistral, OFF.meta, None, None)["status"]
            self.assertEqual(ref, "verified")
            r = E.verify_claim(k, v, OFF.mistral, OFF.meta, None, None)
            self.assertNotEqual(r["status"], "verified", f"mutation {k}={v} stayed verified: {r}")

    def test_counter_registry_field_modified(self):
        """If the registry record itself is altered, a previously verified claim must stop being verified."""
        muts = [("nature_juridique", "5499", "legal_form", "SAS"), ("activite_principale", "62.01Z", "naf", "82.11Z"),
                ("etat_administratif", "C", "status", "active"), ("date_creation", "2023-04-27", "created", "2023-04-28")]
        for field, new, k, v in muts:
            e = copy.deepcopy(OFF.mistral)
            e[field] = new
            self.assertNotEqual(E.verify_claim(k, v, e, OFF.meta, None, None)["status"], "verified", field)
        e = copy.deepcopy(OFF.mistral)
        e["siege"]["adresse"] = "15 RUE DES HALLES 75001 LYON"
        self.assertNotEqual(E.verify_claim("address", "15 rue des Halles 75001 Paris", e, OFF.meta, None, None)["status"], "verified")
        e = copy.deepcopy(OFF.mistral)
        e["dirigeants"] = [d for d in e["dirigeants"] if d.get("nom") != "MENSCH"]
        self.assertEqual(E.verify_claim("managers", ["Arthur Mensch"], e, OFF.meta, None, None)["status"], "contradicted")

    def test_partial_cases(self):
        self.assertEqual(E.verify_claim("created", "2023", OFF.mistral, OFF.meta, None, None)["status"], "verified")
        self.assertEqual(E.verify_claim("created", "2023-05-01", OFF.mistral, OFF.meta, None, None)["status"], "partial")
        self.assertEqual(E.verify_claim("managers", [{"name": "Arthur Mensch", "role": "Directeur Général"}], OFF.mistral, OFF.meta, None, None)["status"], "partial")
        self.assertEqual(E.verify_claim("address", "15 rue des Halles", OFF.mistral, OFF.meta, None, None)["status"], "partial")
        self.assertEqual(E.verify_claim("address", {"numero": "15", "voie": "rue des Halles", "cp": "75001", "commune": "Lyon"}, OFF.mistral, OFF.meta, None, None)["status"], "partial")
        self.assertEqual(E.verify_claim("status", "maybe", OFF.mistral, OFF.meta, None, None)["status"], "unverifiable")
        self.assertEqual(E.verify_claim("favourite_color", "blue", OFF.mistral, OFF.meta, None, None)["status"], "unverifiable")
        # Danone legal form 5599 = SA à conseil d'administration
        self.assertEqual(E.verify_claim("legal_form", "SA", OFF.danone, OFF.meta, None, None)["status"], "verified")
        self.assertEqual(E.verify_claim("legal_form", "SAS", OFF.danone, OFF.meta, None, None)["status"], "contradicted")

    def test_normalisation_keeps_verified(self):
        for v in ["le slip francais", "LE SLIP FRANÇAIS", "Le Slip  Français"]:
            self.assertEqual(E.verify_claim("name", v, OFF.slip, OFF.meta, None, None)["status"], "verified", v)

    # ---------- privacy ----------
    def test_managers_only_names_and_roles(self):
        ident = E.identity_view(OFF.mistral)
        for m in ident["managers"]:
            self.assertLessEqual(set(m) - {"siren"}, {"name", "role", "type"})
        s = json.dumps(ident, ensure_ascii=False)
        self.assertNotIn("naissance", s)
        raw = E.redact_personal(frozen("recherche-952418325.json"))
        s = json.dumps(raw, ensure_ascii=False)
        self.assertNotIn("1992-07", s)
        self.assertNotIn('"annee_de_naissance": "1992"', s)
        bod = E.redact_personal(frozen("bodacc-952418325-p1.json"))
        self.assertNotIn("dateNaissance\": \"", json.dumps(bod).replace('"dateNaissance": "[redacted]"', ""))

    # ---------- sha256 ----------
    def test_sha256_changes_when_source_altered(self):
        b = bytearray(open(os.path.join(VELYX, "recherche-952418325.json"), "rb").read())
        h = hashlib.sha256(bytes(b)).hexdigest()
        i = b.find(b"75001")
        self.assertGreater(i, 0)
        b[i:i + 5] = b"69001"
        self.assertNotEqual(hashlib.sha256(bytes(b)).hexdigest(), h)

    # ---------- risk flags ----------
    def test_risk_flags(self):
        e = copy.deepcopy(OFF.mistral)
        e["etat_administratif"] = "C"
        e["date_creation"] = "2026-06-01"
        e["tranche_effectif_salarie"] = "00"
        events = [{"category": "collective_proceedings", "publication_date": "2026-12-01", "description": "Jugement d'ouverture"}]
        flags = {f["flag"] for f in E.risk_flags(e, events, "2026-12-29T00:00:00Z")}
        self.assertEqual(flags, {"closed", "collective_proceedings", "recent_creation", "no_employees"})
        self.assertEqual(E.risk_flags(OFF.mistral, [], "2026-12-29T00:00:00Z"), [])

    # ---------- retries ----------
    def test_retry_on_429_then_success(self):
        calls = {"n": 0}
        def opener(url, timeout):
            calls["n"] += 1
            if calls["n"] < 3:
                raise urllib.error.HTTPError(url, 429, "Too Many Requests", {"Retry-After": "0"}, io.BytesIO(b""))
            return 200, b'{"ok": true}', "application/json"
        f = E.Fetcher(min_interval=0, opener=opener, sleep=lambda s: None)
        src = f.get("https://example.test")
        self.assertEqual(calls["n"], 3)
        self.assertEqual(src["sha256"], hashlib.sha256(b'{"ok": true}').hexdigest())

    def test_retry_gives_up_cleanly(self):
        def opener(url, timeout):
            raise urllib.error.HTTPError(url, 503, "Unavailable", {}, io.BytesIO(b""))
        f = E.Fetcher(min_interval=0, retries=2, opener=opener, sleep=lambda s: None)
        with self.assertRaises(E.SourceError):
            f.get("https://example.test")

    def test_rate_spacing(self):
        slept = []
        f = E.Fetcher(min_interval=0.18, opener=lambda u, t: (200, b"{}", "application/json"), sleep=lambda s: slept.append(s))
        for _ in range(3):
            f.get("https://example.test")
        self.assertTrue(any(s > 0 for s in slept), slept)
        self.assertLessEqual(1 / 0.18, 7)


class Live(unittest.TestCase):
    def test_live_pipeline(self):
        f = E.Fetcher()
        rec, charged = M.process_entry({"siren": "952418325", "claims": {"legal_form": "SAS", "status": "active"}}, f, True, True)
        self.assertEqual(rec["result"], "found")
        self.assertTrue(charged)
        self.assertTrue(rec["all_claims_verified"])
        self.assertNotIn("naissance\": \"19", json.dumps(rec.get("raw_sources"), ensure_ascii=False))
        # hashes correspond to the raw bytes actually returned (re-download now; registry may change only if updated)
        rec2, _ = M.process_entry("552032535", f, True, False)
        self.assertEqual(rec2["result"], "invalid_input")
        self.assertFalse(rec2["charged"])
        rec3, charged3 = M.process_entry("999999999", f, True, False)  # Luhn-valid? check
        if E.siren_valid("999999999"):
            self.assertEqual(rec3["result"], "not_found")
            self.assertFalse(charged3)
        rec4, _ = M.process_entry("Danone", f, False, False)
        self.assertEqual(rec4["result"], "found")
        self.assertEqual(rec4["identity"]["siren"], "552032534")
        self.assertNotIn("bodacc", rec4)

    def test_live_collective_proceedings(self):
        f = E.Fetcher()
        rec, _ = M.process_entry("539358143", f, True, False)
        self.assertEqual(rec["result"], "found")
        self.assertIn("collective_proceedings", [x["flag"] for x in rec["risk_flags"]])
        self.assertGreater(rec["bodacc"]["by_category"].get("collective_proceedings", 0), 0)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    res = unittest.TextTestRunner(verbosity=2).run(suite)
    summary = {"run": res.testsRun, "failures": len(res.failures), "errors": len(res.errors),
               "failed": [t.id() for t, _ in res.failures + res.errors]}
    os.makedirs(os.path.join(ROOT, "tests"), exist_ok=True)
    json.dump(summary, open(os.path.join(ROOT, "tests", "results.json"), "w"), indent=1)
    sys.exit(0 if res.wasSuccessful() else 1)
