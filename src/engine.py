"""NOVARYS — French Company Verifier engine.

Reuses the verified Velyx engine (/workspace/velyx-rapport-verifie/build.py):
raw official responses are hashed byte-for-byte with SHA-256, and every submitted
claim is compared deterministically against registry fields.

Statuses: verified | partial | contradicted | unverifiable.
A claim is "verified" only when the registry value matches exactly after
normalisation (case, accents, punctuation). Anything looser is at best "partial".
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
NOMENCLATURES = json.load(open(os.path.join(HERE, "data", "nomenclatures.json"), encoding="utf-8"))
LEGAL_FORMS: dict[str, str] = NOMENCLATURES["legal_forms"]["labels"]
NAF_LABELS: dict[str, str] = NOMENCLATURES["naf"]["labels"]

RECHERCHE_URL = "https://recherche-entreprises.api.gouv.fr/search"
BODACC_URL = "https://bodacc-datadila.opendatasoft.com/api/explore/v2.1/catalog/datasets/annonces-commerciales/records"
UA = "NOVARYS-French-Company-Verifier/1.0 (Apify Actor; contact contact@velyx.org)"

TRANCHES = {
    "00": "0 employee", "01": "1 or 2 employees", "02": "3 to 5 employees", "03": "6 to 9 employees",
    "11": "10 to 19 employees", "12": "20 to 49 employees", "21": "50 to 99 employees",
    "22": "100 to 199 employees", "31": "200 to 249 employees", "32": "250 to 499 employees",
    "41": "500 to 999 employees", "42": "1,000 to 1,999 employees", "51": "2,000 to 4,999 employees",
    "52": "5,000 to 9,999 employees", "53": "10,000 employees or more",
    "NN": "non-employer unit or unknown headcount",
}
CATEGORIES = {"PME": "SME (small or medium-sized enterprise)", "ETI": "intermediate-sized enterprise", "GE": "large company"}

# Common abbreviations -> INSEE niveau III legal-form codes.
LEGAL_FORM_ALIASES = {
    "SAS": ["5710"], "SASU": ["5710"], "SOCIETE PAR ACTIONS SIMPLIFIEE": ["5710"],
    "SOCIETE PAR ACTIONS SIMPLIFIEE UNIPERSONNELLE": ["5710"],
    "SARL": ["5499"], "EURL": ["5499"], "SOCIETE A RESPONSABILITE LIMITEE": ["5499"],
    "SA": ["5505", "5510", "5599"], "SOCIETE ANONYME": ["5505", "5510", "5599"],
    "SNC": ["5202"], "SOCIETE EN NOM COLLECTIF": ["5202"],
    "SCI": ["6540"], "SOCIETE CIVILE IMMOBILIERE": ["6540"],
    "EI": ["1000"], "ENTREPRENEUR INDIVIDUEL": ["1000"], "ENTREPRISE INDIVIDUELLE": ["1000"],
    "MICRO ENTREPRISE": ["1000"], "AUTO ENTREPRENEUR": ["1000"], "AUTOENTREPRENEUR": ["1000"],
    "SELARL": ["5485"], "SELAS": ["5785"], "SCA": ["5308"], "SCS": ["5306"],
    "SCOP": [], "GIE": ["6220"], "SCM": ["6589"], "SCP": ["6585"],
}
STATUS_ALIASES = {
    "ACTIVE": "A", "ACTIF": "A", "ACTIFVE": "A", "A": "A", "OPEN": "A", "EN ACTIVITE": "A", "REGISTERED": "A",
    "CLOSED": "C", "CEASED": "C", "CESSEE": "C", "CESSE": "C", "C": "C", "FERMEE": "C", "FERME": "C",
    "INACTIVE": "C", "DISSOLVED": "C", "RADIEE": "C", "STRUCK OFF": "C",
}

CLAIM_ALIASES = {
    "name": "name", "legal_name": "name", "company_name": "name", "denomination": "name", "nom": "name",
    "siren": "siren",
    "siret": "siret", "siret_siege": "siret", "hq_siret": "siret",
    "legal_form": "legal_form", "forme_juridique": "legal_form", "legal_form_code": "legal_form",
    "naf": "naf", "naf_code": "naf", "ape": "naf", "activity_code": "naf", "activite_principale": "naf",
    "address": "address", "hq_address": "address", "adresse": "address", "registered_address": "address",
    "status": "status", "etat": "status", "administrative_status": "status",
    "created": "created", "creation_date": "created", "date_creation": "created", "incorporation_date": "created",
    "managers": "managers", "directors": "managers", "dirigeants": "managers", "officers": "managers",
    "vat": "vat", "vat_number": "vat", "tva": "vat",
    "headcount": "headcount", "employees": "headcount", "effectif": "headcount",
    "postal_code": "postal_code", "code_postal": "postal_code",
    "city": "city", "commune": "city", "ville": "city",
}


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def norm(s) -> str:
    if s is None:
        return ""
    s = unicodedata.normalize("NFKD", str(s))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.upper().replace("’", "'")
    s = re.sub(r"[^A-Z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def digits(s) -> str:
    return re.sub(r"\D", "", str(s or ""))


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------- identifiers
def luhn_ok(num: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(num)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


LA_POSTE = "356000000"


def siren_valid(s: str) -> bool:
    return len(s) == 9 and s.isdigit() and (luhn_ok(s) or s == LA_POSTE)


def siret_valid(s: str) -> bool:
    if len(s) != 14 or not s.isdigit():
        return False
    if s.startswith(LA_POSTE):  # La Poste: sum of digits divisible by 5
        return sum(int(c) for c in s) % 5 == 0
    return luhn_ok(s)


def classify_query(q) -> dict:
    """Return {kind: siren|siret|name|invalid, value, siren?, error?}."""
    if isinstance(q, (int,)) and not isinstance(q, bool):
        q = str(q)
    if not isinstance(q, str):
        return {"kind": "invalid", "value": q, "error": "Each entry must be a string, a number or an object with siren/siret/name."}
    raw = q.strip()
    if not raw:
        return {"kind": "invalid", "value": q, "error": "Empty entry."}
    compact = re.sub(r"[\s.\-]", "", raw)
    if compact.upper().startswith("FR") and len(digits(compact)) == 11:
        compact = digits(compact)[2:]  # French VAT number FR + key(2) + SIREN(9)
    if compact.isdigit():
        if len(compact) == 9:
            if siren_valid(compact):
                return {"kind": "siren", "value": raw, "siren": compact}
            return {"kind": "invalid", "value": raw, "error": f"Invalid SIREN {compact}: the Luhn checksum does not match (typo in the number?)."}
        if len(compact) == 14:
            if siret_valid(compact):
                return {"kind": "siret", "value": raw, "siren": compact[:9], "siret": compact}
            return {"kind": "invalid", "value": raw, "error": f"Invalid SIRET {compact}: the Luhn checksum does not match (typo in the number?)."}
        return {"kind": "invalid", "value": raw, "error": f"'{raw}' is numeric but has {len(compact)} digits; a SIREN has 9 and a SIRET has 14."}
    if len(raw) < 2:
        return {"kind": "invalid", "value": raw, "error": "Company name too short."}
    return {"kind": "name", "value": raw}


# ---------------------------------------------------------------- HTTP
class SourceError(Exception):
    pass


class Fetcher:
    """Polite HTTP client: global spacing between calls, retries with backoff on 429/5xx/network errors."""

    def __init__(self, min_interval: float = 0.18, retries: int = 4, timeout: int = 30, opener=None, sleep=time.sleep):
        self.min_interval = min_interval  # <= ~5.5 req/s, under the 7 req/s limit of recherche-entreprises
        self.retries = retries
        self.timeout = timeout
        self.opener = opener or self._urlopen
        self.sleep = sleep
        self._last = 0.0
        self.calls = 0

    @staticmethod
    def _urlopen(url: str, timeout: int):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", "Accept-Encoding": "identity"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(), r.headers.get("Content-Type")

    def get(self, url: str) -> dict:
        last_err = None
        for attempt in range(self.retries + 1):
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                self.sleep(wait)
            self._last = time.monotonic()
            self.calls += 1
            retry_after = None
            try:
                status, body, ctype = self.opener(url, self.timeout)
                if status == 200:
                    return {"url": url, "status": status, "body": body, "content_type": ctype,
                            "sha256": sha256(body), "retrieved_at": now_utc(), "bytes": len(body)}
                if status == 404:
                    return {"url": url, "status": status, "body": body, "content_type": ctype,
                            "sha256": sha256(body), "retrieved_at": now_utc(), "bytes": len(body)}
                last_err = f"HTTP {status}"
                if status not in (408, 425, 429, 500, 502, 503, 504):
                    break
            except urllib.error.HTTPError as e:
                last_err = f"HTTP {e.code}"
                if e.code == 404:
                    body = e.read() or b""
                    return {"url": url, "status": 404, "body": body, "content_type": None,
                            "sha256": sha256(body), "retrieved_at": now_utc(), "bytes": len(body)}
                if e.code not in (408, 425, 429, 500, 502, 503, 504):
                    break
                try:
                    retry_after = float(e.headers.get("Retry-After")) if e.headers and e.headers.get("Retry-After") else None
                except Exception:
                    retry_after = None
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                last_err = f"network error: {getattr(e, 'reason', e)}"
            if attempt < self.retries:
                self.sleep(min(retry_after or 0, 30) if retry_after else min(0.8 * (2 ** attempt), 15))
        raise SourceError(f"{last_err} after {self.retries + 1} attempts: {url}")


# ---------------------------------------------------------------- sources
def recherche_by_siren_url(siren: str) -> str:
    return RECHERCHE_URL + "?" + urllib.parse.urlencode({"q": siren, "per_page": 5})


def recherche_by_name_url(name: str, per_page: int = 5) -> str:
    return RECHERCHE_URL + "?" + urllib.parse.urlencode({"q": name, "per_page": per_page})


def bodacc_url(siren: str, offset: int = 0) -> str:
    # registre is stored both as "552032534" and "552 032 534"
    spaced = f"{siren[:3]} {siren[3:6]} {siren[6:]}"
    return BODACC_URL + "?" + urllib.parse.urlencode({
        "where": f'registre="{siren}" or registre="{spaced}"', "limit": 100, "offset": offset,
        "order_by": "dateparution desc, id desc"})


def parse_json(src: dict):
    try:
        return json.loads(src["body"].decode("utf-8"))
    except Exception as e:
        raise SourceError(f"Unreadable JSON from {src['url']}: {e}")


def pick_company(payload: dict, siren: str):
    for r in payload.get("results", []) or []:
        if r.get("siren") == siren:
            return r
    return None


def source_meta(sid: str, label: str, src: dict) -> dict:
    return {"id": sid, "label": label, "url": src["url"], "http_status": src["status"], "bytes": src["bytes"],
            "sha256": src["sha256"], "retrieved_at": src["retrieved_at"]}


# ---------------------------------------------------------------- BODACC
def _jload(v):
    if v is None:
        return {}
    if isinstance(v, (dict, list)):
        return v
    try:
        return json.loads(v)
    except Exception:
        return {}


def _personne(a: dict) -> dict:
    p = _jload(a.get("listepersonnes")).get("personne") if isinstance(_jload(a.get("listepersonnes")), dict) else None
    if isinstance(p, list):
        p = p[0] if p else {}
    return p or {}


def bodacc_events(annonces: list[dict]) -> list[dict]:
    out = []
    for a in annonces:
        fam = a.get("familleavis")
        ev = {"id": a.get("id"), "publication_date": a.get("dateparution"), "family": fam,
              "family_label": a.get("familleavis_lib"), "notice_type": a.get("typeavis_lib"),
              "court": a.get("tribunal"), "url": a.get("url_complete")}
        if fam == "collective":
            j = _jload(a.get("jugement"))
            ev["event_date"] = j.get("date")
            ev["category"] = "collective_proceedings"
            ev["description"] = " — ".join(x for x in [j.get("famille"), j.get("nature")] if x) or a.get("familleavis_lib")
        elif fam == "radiation":
            r = _jload(a.get("radiationaurcs"))
            ev["category"] = "strike_off"
            ev["event_date"] = r.get("dateRadiation") or r.get("dateCessationActivite") if isinstance(r, dict) else None
            ev["description"] = "Radiation / strike-off from the register"
        elif fam == "modification":
            m = _jload(a.get("modificationsgenerales"))
            ev["category"] = "modification"
            ev["description"] = (m.get("descriptif") if isinstance(m, dict) else None) or a.get("familleavis_lib")
        elif fam == "creation":
            ev["category"] = "creation"
            ev["description"] = a.get("familleavis_lib")
        elif fam == "dpc":
            d = _jload(a.get("depot"))
            ev["category"] = "accounts_filing"
            ev["description"] = " — ".join(str(x) for x in [d.get("typeDepot"), d.get("dateCloture")] if x) if isinstance(d, dict) else a.get("familleavis_lib")
        elif fam == "vente":
            ev["category"] = "sale_or_transfer"
            ev["description"] = a.get("familleavis_lib")
        else:
            ev["category"] = fam or "other"
            ev["description"] = a.get("familleavis_lib")
        out.append(ev)
    return out


# ---------------------------------------------------------------- identity
def manager_view(d: dict) -> dict:
    if d.get("type_dirigeant") == "personne physique":
        first = (d.get("prenoms") or "").strip()
        last = (d.get("nom") or "").strip()
        name = " ".join(x for x in [first.title() if first else "", last.title() if last else ""] if x)
        return {"name": name or None, "role": d.get("qualite"), "type": "individual"}
    return {"name": d.get("denomination"), "role": d.get("qualite"), "type": "company", "siren": d.get("siren")}


def identity_view(e: dict, requested_siret: str | None = None) -> dict:
    sg = e.get("siege") or {}
    lf = e.get("nature_juridique")
    naf = e.get("activite_principale")
    etat = e.get("etat_administratif")
    tr = e.get("tranche_effectif_salarie")
    ident = {
        "name": e.get("nom_complet"),
        "legal_name": e.get("nom_raison_sociale"),
        "acronym": e.get("sigle"),
        "siren": e.get("siren"),
        "siret_headquarters": sg.get("siret"),
        "vat_numbers": e.get("tva") or [],
        "legal_form_code": lf,
        "legal_form_label": LEGAL_FORMS.get(lf),
        "naf_code": naf,
        "naf_label": NAF_LABELS.get(naf),
        "naf2025_code": e.get("activite_principale_naf25"),
        "creation_date": e.get("date_creation"),
        "closure_date": e.get("date_fermeture"),
        "status": {"A": "active", "C": "closed"}.get(etat, etat),
        "headquarters_address": sg.get("adresse"),
        "headquarters_postal_code": sg.get("code_postal"),
        "headquarters_city": sg.get("libelle_commune"),
        "headcount_band_code": tr,
        "headcount_band": TRANCHES.get(tr),
        "headcount_year": e.get("annee_tranche_effectif_salarie"),
        "company_category": e.get("categorie_entreprise"),
        "company_category_label": CATEGORIES.get(e.get("categorie_entreprise")),
        "establishments_total": e.get("nombre_etablissements"),
        "establishments_open": e.get("nombre_etablissements_ouverts"),
        "is_sole_trader": (e.get("complements") or {}).get("est_entrepreneur_individuel"),
        "managers": [manager_view(d) for d in (e.get("dirigeants") or [])],
        "registry_last_update": e.get("date_mise_a_jour"),
        "registry_url": f"https://annuaire-entreprises.data.gouv.fr/entreprise/{e.get('siren')}",
    }
    if requested_siret:
        match = None
        if sg.get("siret") == requested_siret:
            match = {"siret": requested_siret, "is_headquarters": True, "status": {"A": "active", "C": "closed"}.get(sg.get("etat_administratif"), sg.get("etat_administratif")),
                     "address": sg.get("adresse")}
        for m in e.get("matching_etablissements") or []:
            if m.get("siret") == requested_siret and match is None:
                match = {"siret": requested_siret, "is_headquarters": bool(m.get("est_siege")),
                         "status": {"A": "active", "C": "closed"}.get(m.get("etat_administratif"), m.get("etat_administratif")),
                         "address": m.get("adresse")}
        ident["requested_establishment"] = match or {"siret": requested_siret, "is_headquarters": None, "status": None,
                                                     "address": None, "note": "SIRET not listed among the establishments returned for this SIREN."}
    return ident


def _years_between(d1: str, d2: str) -> float | None:
    try:
        return (date.fromisoformat(d2[:10]) - date.fromisoformat(d1[:10])).days / 365.2425
    except Exception:
        return None


def risk_flags(e: dict, events: list[dict] | None, retrieved_at: str) -> list[dict]:
    flags = []
    if e.get("etat_administratif") == "C":
        flags.append({"flag": "closed", "severity": "high", "detail": f"Legal unit ceased (etat_administratif = C{', closure date ' + e['date_fermeture'] if e.get('date_fermeture') else ''})."})
    if events is not None:
        coll = [x for x in events if x["category"] == "collective_proceedings"]
        if coll:
            last = coll[0]
            flags.append({"flag": "collective_proceedings", "severity": "high",
                          "detail": f"{len(coll)} BODACC notice(s) on collective proceedings; latest {last['publication_date']}: {last.get('description')}."})
        rad = [x for x in events if x["category"] == "strike_off"]
        if rad:
            flags.append({"flag": "strike_off_notice", "severity": "high" if e.get("etat_administratif") == "C" else "medium",
                          "detail": f"BODACC strike-off notice published {rad[0]['publication_date']}."})
    age = _years_between(e.get("date_creation") or "", retrieved_at)
    if age is not None and age < 1:
        flags.append({"flag": "recent_creation", "severity": "low", "detail": f"Created on {e.get('date_creation')}, less than one year before retrieval."})
    tr = e.get("tranche_effectif_salarie")
    if tr in ("00", "NN", None):
        flags.append({"flag": "no_employees", "severity": "info",
                      "detail": f"Headcount band {tr or 'not published'} ({TRANCHES.get(tr, 'not published')})."})
    sg = e.get("siege") or {}
    if sg.get("etat_administratif") == "C" and e.get("etat_administratif") == "A":
        flags.append({"flag": "headquarters_closed", "severity": "medium", "detail": "The legal unit is active but its headquarters establishment is closed (possible transfer)."})
    return flags


# ---------------------------------------------------------------- claims
def _evidence(field, value, src_meta: dict | None, **extra) -> dict:
    d = {"field": field, "value": value}
    if src_meta:
        d["source_url"] = src_meta["url"]
        d["source_sha256"] = src_meta["sha256"]
    d.update({k: v for k, v in extra.items() if v is not None})
    return d


def _tokens(s) -> list[str]:
    return [t for t in norm(s).split(" ") if t]


def verify_claim(key: str, submitted, e: dict, src: dict, events: list[dict] | None, bodacc_src: dict | None) -> dict:
    """Deterministic comparison of one submitted claim. Returns dict with status, evidence, rule."""
    canon = CLAIM_ALIASES.get(str(key).strip().lower())
    res = {"claim": key, "submitted": submitted}
    if canon is None:
        res.update(status="unverifiable", evidence=[], rule=f"Unknown claim key '{key}'. Supported: {', '.join(sorted(set(CLAIM_ALIASES.values())))}.")
        return res
    res["claim_type"] = canon
    sg = e.get("siege") or {}

    if canon == "name":
        names = [e.get("nom_complet"), e.get("nom_raison_sociale"), e.get("sigle"), sg.get("nom_commercial")]
        names = [n for n in names if n]
        ok = any(norm(n) == norm(submitted) for n in names)
        partial = (not ok) and any(norm(submitted) and (norm(submitted) in norm(n) or norm(n) in norm(submitted)) for n in names)
        st = "verified" if ok else ("partial" if partial else "contradicted")
        res.update(status=st, evidence=[_evidence("nom_complet / nom_raison_sociale / sigle", " | ".join(names), src)],
                   rule="Exact equality after normalisation (case, accents, punctuation). Submitted name contained in the registered name (or vice versa) = partial.")
        return res
    if canon == "siren":
        v = e.get("siren")
        ok = digits(submitted) == v and len(digits(submitted)) == 9
        res.update(status="verified" if ok else "contradicted", evidence=[_evidence("siren", v, src)], rule="Equality of the 9 digits.")
        return res
    if canon == "siret":
        v = sg.get("siret")
        d = digits(submitted)
        others = [m.get("siret") for m in e.get("matching_etablissements") or []]
        if d == v:
            st = "verified"
        elif d in others:
            st = "partial"
        else:
            st = "contradicted"
        res.update(status=st, evidence=[_evidence("siege.siret", v, src)],
                   rule="Equality of the 14 digits of the headquarters SIRET. A SIRET belonging to another establishment of the same company = partial.")
        return res
    if canon == "legal_form":
        code = e.get("nature_juridique")
        label = LEGAL_FORMS.get(code)
        s = str(submitted).strip()
        if re.fullmatch(r"\d{4}", s):
            st = "verified" if s == code else "contradicted"
            rule = "4-digit INSEE legal category code compared exactly."
        else:
            n = norm(s)
            alias = LEGAL_FORM_ALIASES.get(n)
            if alias is not None and alias:
                st = "verified" if code in alias else "contradicted"
                rule = f"Abbreviation '{s}' mapped to INSEE code(s) {', '.join(alias)}; compared with nature_juridique."
            elif label and (norm(label) == n):
                st = "verified"
                rule = "Label equality after normalisation with the INSEE legal category label."
            elif label and n and (n in norm(label)):
                st = "partial"
                rule = "Submitted wording is contained in the INSEE label but is not identical = partial."
            else:
                st = "contradicted"
                rule = "No match with the INSEE legal category code, abbreviation or label."
        res.update(status=st, evidence=[_evidence("nature_juridique", f"{code} — {label}" if label else code, src,
                                                   nomenclature=NOMENCLATURES["legal_forms"]["source"])], rule=rule)
        return res
    if canon == "naf":
        code = e.get("activite_principale")
        label = NAF_LABELS.get(code)
        s = str(submitted).strip()
        code_n = re.sub(r"[^0-9A-Z]", "", s.upper())
        reg_n = re.sub(r"[^0-9A-Z]", "", str(code or "").upper())
        if re.fullmatch(r"\d{4}[A-Z]", code_n):
            st = "verified" if code_n == reg_n else "contradicted"
            rule = "NAF rév. 2 code compared exactly (dot optional)."
        elif label and norm(s) == norm(label):
            st = "verified"
            rule = "Submitted activity label equals the official INSEE NAF label."
        else:
            st = "contradicted"
            rule = "Neither the NAF code nor the official NAF label matches."
        res.update(status=st, evidence=[_evidence("activite_principale", f"{code} — {label}" if label else code, src,
                                                   nomenclature=NOMENCLATURES["naf"]["source"])], rule=rule)
        return res
    if canon == "address":
        v = sg.get("adresse")
        if isinstance(submitted, dict):
            num = "-".join(x for x in [sg.get("numero_voie"), sg.get("dernier_numero_voie")] if x)
            parts = {"numero": num, "number": num, "voie": norm(f"{sg.get('type_voie') or ''} {sg.get('libelle_voie') or ''}"),
                     "street": norm(f"{sg.get('type_voie') or ''} {sg.get('libelle_voie') or ''}"),
                     "cp": sg.get("code_postal"), "postal_code": sg.get("code_postal"),
                     "commune": norm(sg.get("libelle_commune")), "city": norm(sg.get("libelle_commune"))}
            checks = []
            unknown = []
            for k, want in submitted.items():
                kk = str(k).lower()
                if kk not in parts:
                    unknown.append(k)
                    continue
                got = parts[kk]
                checks.append(norm(got) == norm(want) if kk not in ("cp", "postal_code", "numero", "number") else digits(got) == digits(want) if kk in ("cp", "postal_code") else str(got) == str(want))
            if not checks:
                st = "unverifiable"
            elif all(checks) and not unknown:
                st = "verified"
            elif any(checks):
                st = "partial"
            else:
                st = "contradicted"
            rule = "Component-by-component comparison (number, street, postal code, city). All identical = verified; only some = partial."
        else:
            a, b = norm(submitted), norm(v)
            if a and a == b:
                st = "verified"
            elif a and b and (a in b or b in a or _address_overlap(a, b)):
                st = "partial"
            else:
                st = "contradicted"
            rule = "Exact equality of the full headquarters address after normalisation. Same tokens in another order or a subset = partial."
        res.update(status=st, evidence=[_evidence("siege.adresse", v, src)], rule=rule)
        return res
    if canon in ("postal_code", "city"):
        field = "siege.code_postal" if canon == "postal_code" else "siege.libelle_commune"
        v = sg.get("code_postal") if canon == "postal_code" else sg.get("libelle_commune")
        ok = (digits(submitted) == digits(v)) if canon == "postal_code" else (norm(submitted) == norm(v))
        res.update(status="verified" if ok and v else "contradicted", evidence=[_evidence(field, v, src)], rule="Exact equality.")
        return res
    if canon == "status":
        v = e.get("etat_administratif")
        want = STATUS_ALIASES.get(norm(submitted))
        if want is None:
            st = "unverifiable"
            rule = "Status wording not recognised. Use active/closed (FR: active/cessée)."
        else:
            st = "verified" if want == v else "contradicted"
            rule = "Mapped to the administrative state code (A = active, C = ceased) and compared."
        res.update(status=st, evidence=[_evidence("etat_administratif", f"{v} — {'active' if v == 'A' else 'closed' if v == 'C' else v}", src)], rule=rule)
        return res
    if canon == "created":
        v = e.get("date_creation")
        s = str(submitted).strip()
        iso = _parse_date(s)
        if iso is None:
            st, rule = "unverifiable", "Creation date not recognised. Use YYYY-MM-DD, DD/MM/YYYY or YYYY."
        elif len(iso) == 4:
            st = "verified" if v and v[:4] == iso else "contradicted"
            rule = "Year compared with date_creation."
        elif iso == v:
            st, rule = "verified", "Full date compared with date_creation."
        elif v and iso[:4] == v[:4]:
            st, rule = "partial", "Same year but different day/month = partial."
        else:
            st, rule = "contradicted", "Full date compared with date_creation."
        res.update(status=st, evidence=[_evidence("date_creation", v, src)], rule=rule)
        return res
    if canon == "managers":
        ds = e.get("dirigeants") or []
        shown = [f"{m['name']} — {m['role']}" for m in (manager_view(d) for d in ds)]
        items = submitted if isinstance(submitted, list) else [submitted]
        if not ds:
            res.update(status="unverifiable", evidence=[_evidence("dirigeants[]", "no manager published", src)], rule="The registry publishes no manager for this company.")
            return res
        per = []
        for it in items:
            if isinstance(it, dict):
                nm = it.get("name") or " ".join(x for x in [it.get("first_name") or it.get("prenom"), it.get("last_name") or it.get("nom")] if x)
                role = it.get("role") or it.get("qualite")
            else:
                nm, role = str(it), None
                if "—" in nm or " - " in nm:
                    parts = re.split(r"\s+—\s+|\s+-\s+", nm, maxsplit=1)
                    nm, role = parts[0], parts[1]
            want = set(_tokens(nm))
            hit = None
            for d in ds:
                if d.get("type_dirigeant") == "personne physique":
                    have = set(_tokens(d.get("nom"))) | set(_tokens(d.get("prenoms")))
                    last = set(_tokens(d.get("nom")))
                    if want and last and last <= want and want <= have:
                        hit = d
                        break
                else:
                    if norm(d.get("denomination")) == norm(nm):
                        hit = d
                        break
            if hit is None:
                per.append({"submitted": it, "status": "contradicted"})
            elif role and norm(role) != norm(hit.get("qualite")):
                per.append({"submitted": it, "status": "partial", "registry_role": hit.get("qualite")})
            else:
                per.append({"submitted": it, "status": "verified", "registry_role": hit.get("qualite")})
        sts = [p["status"] for p in per]
        if sts and all(s == "verified" for s in sts):
            st = "verified"
        elif any(s in ("verified", "partial") for s in sts):
            st = "partial"
        else:
            st = "contradicted"
        res.update(status=st, evidence=[_evidence("dirigeants[] (nom, prenoms, qualite)", " ; ".join(shown), src)],
                   rule="Each submitted manager must match a published manager: surname fully present and every submitted token belonging to the published name. Name found with a different role = partial. All submitted managers verified = verified; some = partial.",
                   per_manager=per)
        return res
    if canon == "vat":
        vs = e.get("tva") or []
        s = int(e.get("siren"))
        key = (12 + 3 * (s % 97)) % 97
        computed = f"FR{key:02d}{e.get('siren')}"
        ok = norm(submitted) in [norm(x) for x in vs] or (not vs and norm(submitted) == norm(computed))
        st = "verified" if ok else "contradicted"
        res.update(status=st, evidence=[_evidence("tva", ", ".join(vs) if vs else "—", src, cross_check=f"VAT key computed from SIREN = {computed}")],
                   rule="Presence in the published VAT list, or equality with the VAT number computed from the SIREN when the list is empty.")
        return res
    if canon == "headcount":
        v = e.get("tranche_effectif_salarie")
        s = str(submitted).strip()
        if s in TRANCHES:
            st = "verified" if s == v else "contradicted"
            rule = "Headcount band code compared exactly."
        elif v and norm(s) in (norm(TRANCHES.get(v)), norm(TRANCHES.get(v, "").replace(",", " "))):
            st, rule = "verified", "Headcount band label compared."
        else:
            st, rule = "contradicted", "Headcount band code or label compared."
        res.update(status=st, evidence=[_evidence("tranche_effectif_salarie", f"{v} — {TRANCHES.get(v)}", src)], rule=rule)
        return res
    res.update(status="unverifiable", evidence=[], rule="Unsupported claim.")
    return res


def _address_overlap(a: str, b: str) -> bool:
    ta, tb = set(a.split()), set(b.split())
    if not ta or not tb:
        return False
    small, big = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return small <= big


def _parse_date(s: str) -> str | None:
    s = s.strip()
    if re.fullmatch(r"\d{4}", s):
        return s
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return s
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", s)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return None


# ---------------------------------------------------------------- raw redaction
_BIRTH_KEYS = {"annee_de_naissance", "date_de_naissance"}


def redact_personal(obj):
    """Remove managers' birth month/year from raw sources before returning them."""
    if isinstance(obj, dict):
        return {k: ("[redacted]" if k in _BIRTH_KEYS and v is not None else redact_personal(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact_personal(x) for x in obj]
    if isinstance(obj, str) and ("annee_de_naissance" in obj or "date_de_naissance" in obj or "dateNaissance" in obj):
        try:
            return json.dumps(redact_personal(json.loads(obj)), ensure_ascii=False)
        except Exception:
            return re.sub(r'"(annee_de_naissance|date_de_naissance|dateNaissance)"\s*:\s*"[^"]*"', r'"\1": "[redacted]"', obj)
    return obj
