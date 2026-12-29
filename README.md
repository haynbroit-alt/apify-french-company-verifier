## What does French Company Verifier do?

**French Company Verifier** checks any French company by **SIREN**, **SIRET**, French **VAT number** or **company name** against the official French registers, and returns a clean, structured record with a **SHA-256 proof** of every official response used.

It reads two official open-data sources:

- the [API Recherche d'entreprises](https://recherche-entreprises.api.gouv.fr) (DINUM), which combines **Sirene** (INSEE) and the **RNE** (Registre national des entreprises);
- [BODACC](https://www.bodacc.fr) legal announcements (DILA open data): collective proceedings, strike-offs, modifications, creations and accounts filings.

You can also submit **claims** about a company (legal form, NAF code, address, status, creation date, managers…). Each claim is compared **deterministically** with the registry field and marked **verified**, **partial**, **contradicted** or **unverifiable**, with the exact field, value, source URL and SHA-256 as evidence. No AI guess is involved: a claim is *verified* only when the registry value matches exactly after normalisation.

Use it as a **French company verification API**, a **SIREN lookup API** or a **KYB / supplier due-diligence** tool, from the Apify Console, the API, scheduled runs, or as a tool for **AI agents** through the Apify MCP server.

## Why use French Company Verifier?

- ✅ **Official sources only**, with the retrieval timestamp and the SHA-256 of each raw response, so any result can be audited later.
- ✅ **Claim verification** built in: check what a supplier, a lead or an AI-generated answer says about a company.
- ✅ **Risk flags**: closed company, collective proceedings (safeguard, receivership, liquidation), strike-off notice, created less than a year ago, no employees.
- ✅ **Privacy-aware**: managers are returned with **names and roles only**; birth month/year published by the registry is never included.
- ✅ **Clear errors**: SIREN and SIRET are checked with the **Luhn** algorithm before any call, so typos are reported instead of silently returning another company.
- ✅ **Fair billing**: only companies actually found are charged. Invalid numbers, companies not found and source errors are free.
- ✅ Works with Apify **scheduling, API, webhooks and integrations** (Make, Zapier, n8n, Google Sheets).

### Use cases

| Use case | How it helps |
| --- | --- |
| **KYB / KYC onboarding** | Confirm that a business customer exists, is active, and that its legal form and address match the documents provided. |
| **Supplier due diligence** | Spot closed companies, collective proceedings or very recent creations before signing or paying. |
| **Lead enrichment** | Turn a list of SIRENs, SIRETs or names into official identity, NAF activity, headcount band and managers. |
| **AI agents and RAG checks** | Give an agent a tool that verifies company facts and returns evidence, instead of trusting generated statements. |
| **Compliance archives** | Keep the SHA-256 and timestamp of the official response as proof of what the registry said on a given day. |

## What data does it return?

| Field | Description |
| --- | --- |
| `identity.name`, `identity.siren`, `identity.siret_headquarters` | Company name, SIREN and headquarters SIRET |
| `identity.legal_form_code` / `legal_form_label` | INSEE legal category (e.g. 5710 — SAS) |
| `identity.naf_code` / `naf_label` | Main activity (NAF rév. 2) with official INSEE label |
| `identity.creation_date`, `identity.status` | Creation date and status (active / closed) |
| `identity.headquarters_address` | Headquarters address, postal code and city |
| `identity.headcount_band` | Employee band (e.g. "10 to 19 employees") |
| `identity.managers` | Managers and officers, names and roles only |
| `identity.vat_numbers` | French VAT number |
| `bodacc.events` | BODACC announcements with dates, category, description and link |
| `risk_flags`, `risk_level` | Risk flags and overall level (low / medium / high) |
| `claims_verification`, `claims_summary` | Status and evidence for each submitted claim |
| `sources[].sha256`, `retrieved_at` | SHA-256 of each raw official response and retrieval time |

## How to verify a French company

1. Open the **Input** tab.
2. Paste your companies in **Companies**: SIRENs, SIRETs, VAT numbers, names, or objects with claims.
3. Keep **Include BODACC legal announcements** on to get legal events and risk flags.
4. Click **Start**.
5. Download the results as **JSON, CSV, Excel or HTML**, or read them through the API.

## How much does it cost?

The Actor uses **pay-per-event** pricing: **$0.01 per company found** (see the pricing section on this page for the current price). Entries that are invalid, not found, or that fail because a source is unavailable are **not charged**. Checking claims does not cost extra.

Example: verifying 1,000 suppliers costs about $10.

## Input

See the **Input** tab for all options.

```json
{
  "companies": [
    "552032534",
    "95241832500025",
    "Mistral AI",
    {
      "siren": "952418325",
      "claims": {
        "legal_form": "SAS",
        "naf": "82.11Z",
        "status": "active",
        "created": "2023-04-28",
        "managers": ["Arthur Mensch"],
        "address": "15 rue des Halles 75001 Paris"
      }
    }
  ],
  "includeBodacc": true,
  "includeRawSources": false
}
```

- **companies**: list of SIREN (9 digits), SIRET (14 digits), French VAT numbers (`FR` + 11 digits), company names, or objects `{"siren" | "siret" | "name": ..., "claims": {...}}`. Up to 1,000 entries per run.
- **claims** keys: `name`, `siren`, `siret`, `legal_form`, `naf`, `address`, `postal_code`, `city`, `status`, `created`, `managers`, `vat`, `headcount`. Legal forms can be given as a code (`5710`) or an abbreviation (`SAS`, `SARL`, `SA`, `SCI`, `EI`…).
- **includeBodacc** (default `true`): fetch BODACC announcements.
- **includeRawSources** (default `false`): attach raw source responses, with managers' birth month/year removed.
- **maxCompanies**: optional cap on the number of entries processed.

## Output

Example (shortened):

```json
{
  "input": { "siren": "952418325", "claims": { "legal_form": "SAS", "status": "active" } },
  "input_type": "siren",
  "result": "found",
  "retrieved_at": "2026-12-29T14:44:39Z",
  "identity": {
    "name": "MISTRAL AI",
    "siren": "952418325",
    "siret_headquarters": "95241832500025",
    "legal_form_code": "5710",
    "legal_form_label": "SAS, société par actions simplifiée",
    "naf_code": "82.11Z",
    "naf_label": "Services administratifs combinés de bureau",
    "creation_date": "2023-04-28",
    "status": "active",
    "headquarters_address": "15 RUE DES HALLES 75001 PARIS",
    "headcount_band": "100 to 199 employees",
    "managers": [
      { "name": "Arthur Hubert Jean Mensch", "role": "Président de SAS", "type": "individual" }
    ]
  },
  "bodacc": { "announcements_total": 21, "by_category": { "modification": 20, "creation": 1 }, "events": ["…"] },
  "risk_flags": [],
  "risk_level": "low",
  "claims_verification": [
    {
      "claim": "legal_form",
      "submitted": "SAS",
      "status": "verified",
      "evidence": [
        {
          "field": "nature_juridique",
          "value": "5710 — SAS, société par actions simplifiée",
          "source_url": "https://recherche-entreprises.api.gouv.fr/search?q=952418325&per_page=5",
          "source_sha256": "ba6282…"
        }
      ]
    }
  ],
  "claims_summary": { "verified": 2, "partial": 0, "contradicted": 0, "unverifiable": 0, "total": 2 },
  "all_claims_verified": true,
  "sources": [
    { "id": "recherche-entreprises", "url": "https://recherche-entreprises.api.gouv.fr/search?q=952418325&per_page=5", "sha256": "ba6282…", "retrieved_at": "2026-12-29T14:44:39Z" }
  ],
  "charged": true
}
```

Invalid entry:

```json
{
  "input": "552032535",
  "input_type": "invalid",
  "result": "invalid_input",
  "error": "Invalid SIREN 552032535: the Luhn checksum does not match (typo in the number?).",
  "charged": false
}
```

### Claim statuses

| Status | Meaning |
| --- | --- |
| **verified** | The registry value matches the claim exactly after normalisation (case, accents, punctuation). |
| **partial** | Close but not identical: same year but different day, name contained in the registered name, manager found with another role, address partly matching. |
| **contradicted** | The registry says something else. |
| **unverifiable** | The claim cannot be checked (unknown key, unrecognised wording, no manager published). |

## Use it from an AI agent (MCP)

Add this Actor to the [Apify MCP server](https://mcp.apify.com). An agent can then call it with a list of SIRENs or names and, optionally, the claims it wants to check. Every field has a description, and the output is flat enough to be read directly by a model.

## Tips

- Prefer **SIREN or SIRET** over names: a name search returns the best match plus up to 5 candidates in `name_match`, so you can check `exact_name_match`.
- Set `includeBodacc: false` if you only need identity data; runs are faster.
- Use `maxCompanies` or your run's maximum cost to control spending.

## Limits

- Data is **as published by the official registries at retrieval time**. Registries are updated continuously; a later download of the same URL may legitimately differ from the stored SHA-256.
- The SHA-256 proves which bytes were received and when. It does not certify the company beyond what the official registers publish.
- Headcount is published as a band, sometimes for a previous year.
- Some sole traders have restricted publication; their details may be incomplete.
- BODACC coverage starts in 2008 and depends on publication by the courts.
- Risk flags are indicators derived from official data, not a credit score or legal advice.

## FAQ

### How do I check if a SIREN is valid?
A SIREN has 9 digits and must satisfy the Luhn checksum (La Poste, 356000000, is the official exception). This Actor checks it before calling the registry and returns a clear error for typos.

### What is the difference between SIREN and SIRET?
The SIREN identifies the company (legal unit). The SIRET identifies one establishment and is the SIREN plus a 5-digit NIC. When you give a SIRET, the Actor verifies the company and tells you whether that SIRET is the headquarters.

### Can I verify what a supplier told me?
Yes. Add `claims` to the entry. Each claim comes back as verified, partial, contradicted or unverifiable, with the registry field and value.

## Français

**Vérificateur d'entreprise française (SIREN/SIRET)** : contrôle une entreprise à partir de son SIREN, de son SIRET, de son numéro de TVA ou de son nom dans les registres officiels (Sirene/RNE via l'API Recherche d'entreprises, BODACC). Il renvoie l'identité officielle, les dirigeants (nom et fonction uniquement), les annonces légales, des alertes de risque (cessation, procédure collective, création récente, aucun salarié) et l'empreinte **SHA-256** de chaque réponse officielle. Vous pouvez aussi soumettre des affirmations à vérifier : chacune est classée **vérifiée**, **partielle**, **contredite** ou **invérifiable**, avec la preuve. Seules les entreprises trouvées sont facturées. Contact : [contact@velyx.org](mailto:contact@velyx.org).

## Support

Questions, bugs or feature requests: use the **Issues** tab, or write to **NOVARYS** at [contact@velyx.org](mailto:contact@velyx.org). Programmatic access is described in the **API** tab.

Data sources: API Recherche d'entreprises (DINUM), BODACC (DILA), INSEE nomenclatures. This Actor is not affiliated with these organisations.

Personal data: results contain public registry data, which may include names of managers and sole traders. Under the GDPR and other laws, only process personal data when you have a legitimate reason to do so.
