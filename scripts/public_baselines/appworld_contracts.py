"""Original AppWorld OpenAPI response contracts for dynamically discovered tools."""
from common import ROOT, read
from native_schemas import annotated

ROLES = "name phone_number email password account_name access_token date amount first_name message sent_at transaction_id text_message_id".split()


def contracts():
    docs = ROOT / ".uv-cache/public-bench/AppWorld/data/api_docs"
    specs = {}
    for file in (docs / "openapi").glob("*.json"):
        outputs = {m["operationId"]:m["responses"]["200"]["content"]["application/json"]["schema"]
                   for methods in read(file)["paths"].values() for m in methods.values() if "operationId" in m}
        for t in read(docs / "function_calling" / file.name):
            fn = t["function"]
            name = fn["name"]
            for parameter in fn["parameters"].get("properties",{}).values():
                parameter.pop("embed",None)  # FastAPI transport annotation.
            # Only original response schemas enter the contract registry.
            specs[name] = dict(input=fn["parameters"], output=annotated(outputs[name]),
                               version="AppWorld-openapi-v1", effect="UNKNOWN")
    return specs
