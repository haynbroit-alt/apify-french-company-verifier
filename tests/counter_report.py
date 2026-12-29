import sys, os, json, copy
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
import engine as E
from test_verifier import OFF
base = {"legal_form": "SAS", "naf": "82.11Z", "status": "active", "created": "2023-04-28",
        "managers": ["Arthur Mensch"], "address": "15 rue des Halles 75001 Paris", "name": "Mistral AI",
        "siren": "952418325", "siret": "95241832500025", "vat": "FR95952418325", "city": "Paris", "postal_code": "75001"}
mutations = [("legal_form", "SARL"), ("legal_form", "5711"), ("legal_form", "SA"), ("naf", "62.01Z"), ("naf", "82.11Y"),
    ("status", "closed"), ("status", "cessée"), ("created", "2023-04-29"), ("created", "2022-04-28"), ("created", "2024"),
    ("managers", ["Arthur Dupont"]), ("managers", ["Arthur Mensch", "Jean Inconnu"]), ("address", "16 rue des Halles 75001 Paris"),
    ("address", "15 rue des Halles 69001 Lyon"), ("name", "Mistral AI SAS France Groupe"), ("name", "Mistral IA"),
    ("siren", "952418326"), ("siret", "95241832500026"), ("vat", "FR96952418325"), ("city", "Lyon"), ("postal_code", "75002")]
rows = []
for k, v in mutations:
    st = E.verify_claim(k, v, OFF.mistral, OFF.meta, None, None)["status"]
    rows.append({"claim": k, "modified_value": v, "status": st, "ok": st != "verified"})
for field, new, k in [("nature_juridique", "5499", "legal_form"), ("activite_principale", "62.01Z", "naf"), ("etat_administratif", "C", "status"), ("date_creation", "2023-04-27", "created")]:
    e = copy.deepcopy(OFF.mistral); e[field] = new
    st = E.verify_claim(k, base[k], e, OFF.meta, None, None)["status"]
    rows.append({"claim": k, "registry_field_modified": f"{field}={new}", "status": st, "ok": st != "verified"})
ok = sum(r["ok"] for r in rows)
print(f"{ok}/{len(rows)} contre-tests : aucune valeur modifiée vérifiée")
json.dump(rows, open(os.path.join(os.path.dirname(__file__), 'counter_report.json'), 'w'), ensure_ascii=False, indent=1)
