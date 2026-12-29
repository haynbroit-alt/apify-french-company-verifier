import json
def f(type, description, example, extra=None):
    d = {"type": type, "description": description, "nullable": True, "example": example}
    if extra: d.update(extra)
    return d
def obj(description, properties, example):
    return {"type": "object", "description": description, "properties": properties, "required": [], "additionalProperties": True, "nullable": True, "example": example}
def arr(description, items, example):
    return {"type": "array", "description": description, "items": items, "nullable": True, "example": example}
props = {
  "input": f(["string", "object"], "The input entry exactly as submitted (string, or object with siren/siret/name and optional claims).", "552032534"),
  "input_type": f("string", "How the entry was interpreted: siren, siret, name or invalid.", "siren", {"enum": ["siren", "siret", "name", "invalid"]}),
  "result": f("string", "Outcome for this entry: found (company verified), not_found, invalid_input (e.g. Luhn check failed) or source_error.", "found", {"enum": ["found", "not_found", "invalid_input", "source_error"]}),
  "error": f("string", "Human-readable explanation when result is not 'found'.", "Invalid SIREN 552032535: the Luhn checksum does not match (typo in the number?)."),
  "retrieved_at": f("string", "UTC timestamp (ISO 8601) at which the official sources were retrieved.", "2026-12-29T14:44:39Z"),
  "identity": obj("Official identity of the company as published by Sirene/RNE.", {
    "name": f("string", "Full name as published (may include trade name and acronym).", "EXAMPLE COMPANY"),
    "legal_name": f("string", "Legal name (denomination or name of the sole trader).", "EXAMPLE COMPANY"),
    "acronym": f("string", "Acronym (sigle), if any.", None),
    "siren": f("string", "SIREN, 9-digit company identifier.", "123456789"),
    "siret_headquarters": f("string", "SIRET of the headquarters establishment, 14 digits.", "12345678900012"),
    "vat_numbers": arr("French intra-EU VAT numbers published for the company.", {"type": "string"}, ["FR00123456789"]),
    "legal_form_code": f("string", "INSEE legal category code (categorie juridique, niveau III).", "5710"),
    "legal_form_label": f("string", "INSEE label of the legal category.", "SAS, societe par actions simplifiee"),
    "naf_code": f("string", "Main activity code, NAF rev. 2.", "62.01Z"),
    "naf_label": f("string", "INSEE label of the NAF rev. 2 sub-class.", "Programmation informatique"),
    "naf2025_code": f("string", "Main activity code in the NAF 2025 nomenclature, if published.", "62.10Y"),
    "creation_date": f("string", "Creation date of the legal unit (YYYY-MM-DD).", "2020-01-15"),
    "closure_date": f("string", "Closure date of the legal unit, if ceased.", None),
    "status": f("string", "Administrative status: active or closed.", "active"),
    "headquarters_address": f("string", "Full address of the headquarters.", "1 RUE EXEMPLE 75001 PARIS"),
    "headquarters_postal_code": f("string", "Postal code of the headquarters.", "75001"),
    "headquarters_city": f("string", "City of the headquarters.", "PARIS"),
    "headcount_band_code": f("string", "Sirene employee band code.", "11"),
    "headcount_band": f("string", "Employee band in plain English.", "10 to 19 employees"),
    "headcount_year": f("string", "Year of the employee band.", "2024"),
    "company_category": f("string", "Company size category: PME, ETI or GE.", "PME"),
    "company_category_label": f("string", "Company size category in English.", "SME (small or medium-sized enterprise)"),
    "establishments_total": f("integer", "Number of establishments.", 2),
    "establishments_open": f("integer", "Number of open establishments.", 1),
    "is_sole_trader": f("boolean", "True if the legal unit is a sole trader (entrepreneur individuel).", False),
    "managers": arr("Managers and officers: names and roles only (no birth data).", {"type": "object"}, [{"name": "Jane Doe", "role": "President de SAS", "type": "individual"}]),
    "registry_last_update": f("string", "Last update timestamp reported by the registry.", "2026-12-29T10:13:57"),
    "registry_url": f("string", "Public page of the company on the official Annuaire des Entreprises.", "https://annuaire-entreprises.data.gouv.fr/entreprise/123456789"),
    "requested_establishment": obj("When the input was a SIRET: the matching establishment.", {
      "siret": f("string", "Requested SIRET.", "12345678900012"),
      "is_headquarters": f("boolean", "True if the requested SIRET is the headquarters.", True),
      "status": f("string", "Status of the establishment.", "active"),
      "address": f("string", "Address of the establishment.", "1 RUE EXEMPLE 75001 PARIS"),
    }, {"siret": "12345678900012", "is_headquarters": True, "status": "active"}),
  }, {"siren": "123456789", "name": "EXAMPLE COMPANY", "status": "active"}),
  "name_match": obj("When the input was a company name: how the name was matched and the other candidates returned by the registry.", {
    "query": f("string", "Name searched.", "Example Company"),
    "matched_siren": f("string", "SIREN of the company selected.", "123456789"),
    "exact_name_match": f("boolean", "True if the selected company's name equals the query after normalisation.", True),
    "candidates": arr("Up to 5 candidates returned by the registry search.", {"type": "object"}, []),
  }, {"query": "Example Company", "matched_siren": "123456789", "exact_name_match": True}),
  "bodacc": obj("BODACC legal announcements for the company (when includeBodacc is true).", {
    "announcements_total": f("integer", "Number of BODACC announcements found.", 3),
    "by_category": obj("Count of announcements per category.", {}, {"modification": 2, "creation": 1}),
    "events": arr("Announcements, newest first: collective proceedings, strike-offs, modifications, creations, accounts filings, sales.", {"type": "object"}, []),
  }, {"announcements_total": 3}),
  "bodacc_error": f("string", "Set if BODACC could not be read; the rest of the record is still delivered.", None),
  "risk_flags": arr("Risk flags: closed, collective_proceedings, strike_off_notice, recent_creation (<1 year), no_employees, headquarters_closed.", {"type": "object"}, []),
  "risk_level": f("string", "Highest severity among risk flags: high, medium or low.", "low", {"enum": ["low", "medium", "high"]}),
  "claims_verification": arr("One result per submitted claim: verified, partial, contradicted or unverifiable, with the registry field, value, source URL and SHA-256.", {"type": "object"}, [{"claim": "legal_form", "submitted": "SAS", "status": "verified"}]),
  "claims_summary": obj("Count of claims per status.", {
    "verified": f("integer", "Claims exactly confirmed by the registry.", 5),
    "partial": f("integer", "Claims partly matching.", 0),
    "contradicted": f("integer", "Claims contradicted by the registry.", 0),
    "unverifiable": f("integer", "Claims that cannot be checked.", 0),
    "total": f("integer", "Number of claims checked.", 5),
  }, {"verified": 5, "partial": 0, "contradicted": 0, "unverifiable": 0, "total": 5}),
  "all_claims_verified": f("boolean", "True if every submitted claim is verified.", True),
  "sources": arr("Official sources used, with URL, retrieval time and SHA-256 of the raw response bytes.", {"type": "object"}, []),
  "proof": obj("How the SHA-256 proof is computed, plus the INSEE nomenclatures used for labels.", {
    "algorithm": f("string", "Hash algorithm.", "SHA-256"),
    "method": f("string", "Explanation of the proof.", "Each SHA-256 is computed on the exact bytes of the official response at retrieval time."),
  }, {"algorithm": "SHA-256"}),
  "raw_sources": obj("Raw JSON responses of the sources, with managers' birth month/year removed (only when includeRawSources is true).", {}, {}),
  "raw_sources_note": f("string", "Note about redaction of raw sources.", None),
  "charged": f("boolean", "True if this record is billable (company found). Not found, invalid and error records are free.", True),
}
schema = {
  "actorSpecification": 1,
  "fields": {"$schema": "http://json-schema.org/draft-07/schema#", "type": "object", "properties": props, "required": [], "additionalProperties": True},
  "views": {
    "overview": {
      "title": "Overview", "description": "Verification result per company at a glance",
      "transformation": {"fields": ["result", "identity.siren", "identity.name", "identity.status", "identity.legal_form_label", "identity.naf_code", "identity.creation_date", "identity.headquarters_address", "risk_level", "claims_summary", "retrieved_at"]},
      "display": {"component": "table", "properties": {
        "result": {"label": "Result", "format": "text"},
        "identity.siren": {"label": "SIREN", "format": "text"},
        "identity.name": {"label": "Company", "format": "text"},
        "identity.status": {"label": "Status", "format": "text"},
        "identity.legal_form_label": {"label": "Legal form", "format": "text"},
        "identity.naf_code": {"label": "NAF", "format": "text"},
        "identity.creation_date": {"label": "Created", "format": "text"},
        "identity.headquarters_address": {"label": "Headquarters", "format": "text"},
        "risk_level": {"label": "Risk", "format": "text"},
        "claims_summary": {"label": "Claims", "format": "object"},
        "retrieved_at": {"label": "Retrieved at", "format": "text"}}}},
    "claims": {
      "title": "Claim checks", "description": "Submitted claims and their verification status",
      "transformation": {"fields": ["identity.siren", "identity.name", "all_claims_verified", "claims_summary", "claims_verification"]},
      "display": {"component": "table", "properties": {
        "identity.siren": {"label": "SIREN", "format": "text"},
        "identity.name": {"label": "Company", "format": "text"},
        "all_claims_verified": {"label": "All verified", "format": "boolean"},
        "claims_summary": {"label": "Summary", "format": "object"},
        "claims_verification": {"label": "Claims", "format": "array"}}}},
  },
}
json.dump(schema, open("/workspace/apify-novarys-verifier/.actor/dataset_schema.json", "w"), indent=4, ensure_ascii=False)
print(len(props))
