# Pricing plan — French Company Verifier (NOVARYS)

Model: pay per event (PPE).

| Event | Name in code | Price (FREE tier) | When charged |
| --- | --- | --- | --- |
| Company verified | `company-verified` | **$0.01** | Once per input entry that resolves to a company found in the official register (pushed with `charged_event_name`). |
| Actor start | synthetic `apify-actor-start` | $0 | Remove or set to $0. |
| Default dataset item | synthetic `apify-default-dataset-item` | — | Do not use: invalid / not-found records are pushed without an event and must stay free. |

Not charged: invalid SIREN/SIRET (Luhn), company not found, source errors, duplicates.

Platform usage costs: keep them on the developer side (do not transfer to users), so the user price stays predictable. One company = 1 call to Recherche d'entreprises + 1 BODACC call (usually), at ≤ 5.5 requests/second.

## Comparable Actors on Apify Store (checked 29 Dec 2026)

| Actor | Users | Price per company |
| --- | --- | --- |
| titoune33/french-company-data | 7 | $0.001 |
| tagadanar/french-company-contacts | 54 | $0.002 (company matched) |
| blueskyscraper/europe-company-registry-scraper | 28 | $0.002 |
| logiover/france-company-registry-scraper | 43 | $0.0035 |
| epicscrapers/pappers-scraper | 83 | $0.004 |
| bovi/companies-france | 51 | $0.004 |
| euroscrape/france-companies | 28 | $0.004 |
| corent1robert/recherche-entreprises-scraper | 96 | $0.00599 |
| dltik/pappers-sirene-scraper | 226 | $0.008 |
| inexhaustible_glass/frhawk | 9 | $0.01 |
| atesen-software/french-company-financials-ratios | 3 | $0.01 |
| dltik/pappers-enrichment-bundle | 52 | $0.012 |
| dr1ms/french-company-enricher | 31 | $0.015 |

Positioning: $0.01 is in the upper-middle of the range, justified by claim verification, BODACC risk flags and SHA-256 proof, which none of the plain lookup Actors list. If early usage is low, $0.008 is the fallback (a price decrease takes effect immediately).

Net revenue: Apify keeps 20 %, so about $0.008 per company verified before platform usage costs.

## Console steps (Publishing tab)

1. Actor > Publishing > Monetization > Set up monetization.
2. Pricing: Store discount tiers (default).
3. Primary event: custom event `company-verified`, $0.01, title "Company verified", description "One company found in the official French register, with identity, BODACC events, risk flags, claim checks and SHA-256 proof. Invalid, not found and error entries are free."
4. Default events: set Actor start to $0 or remove it.
5. Finish monetization setup.
6. Publish to Store.
