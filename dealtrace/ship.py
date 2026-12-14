"""Optional managed indexing check, isolated from SelfGraph and evaluation."""

import json
import os
import time
from pathlib import Path

import httpx

from .corpus import original


def main():
    key = (
        os.getenv("HYDRADB_API_KEY")
        or (Path.home() / ".config/dealtrace/ship.key").read_text().strip()
    )
    scope = {
        "database": os.getenv("HYDRADB_DATABASE", "default-tenant"),
        "collection": "dealtrace_public_cuad_v1",
    }
    with httpx.Client(
        base_url="https://api.hydradb.com",
        headers={"Authorization": "Bearer " + key, "API-Version": "2"},
        timeout=45,
    ) as client:

        def call(method, path, **kwargs):
            response = client.request(method, path, **kwargs)
            response.raise_for_status()
            return response.json()["data"]

        infra = call(
            "GET", "/databases/status", params={"database": scope["database"]}
        )["infra"]
        if not infra["ready_for_ingestion"]:
            raise RuntimeError("Ship database not ready")
        text = next(
            line
            for line in original().splitlines()
            if line.startswith("14.6 Assignment.")
        )
        uid = "dealtrace_cuad_cytodyn_14_6_v1"
        info = call(
            "POST",
            "/context/ingest",
            data={
                **scope,
                "type": "knowledge",
                "upsert": "false",
                "document_metadata": json.dumps([{"id": uid}]),
            },
            files={"documents": ("cytodyn-14-6.txt", text, "text/plain")},
        )["results"][0]
        print("Ship ingestion", info.get("status"), info.get("error_code"))
        for _ in range(60):
            status = call("GET", "/context/status", params={**scope, "ids": uid})[
                "statuses"
            ][0]
            if status["indexing_status"] == "completed":
                break
            if status["indexing_status"] == "errored":
                raise RuntimeError(status.get("error_code"))
            time.sleep(3)
        else:
            raise TimeoutError("Indexing did not finish in three minutes")
        data = call(
            "POST",
            "/query",
            json={
                **scope,
                "type": "knowledge",
                "query_by": "hybrid",
                "mode": "fast",
                "query": "Is a Change of Control an assignment for Vyera?",
            },
        )
        if "Vyera" not in json.dumps(data.get("chunks", [])):
            raise RuntimeError("Expected passage not returned")
        print("Ship returned the public Vyera assignment clause.")


if __name__ == "__main__":
    main()
