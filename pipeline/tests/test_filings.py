import json

from pipeline.extract import filings


class FakeResponse:
    status_code = 200
    headers = {"x-ratelimit-remaining": "50"}

    def __init__(self, results):
        self._results = results

    def raise_for_status(self):
        pass

    def json(self):
        return {"results": self._results}


class FakeClient:
    def __init__(self):
        self.requests = []

    def get(self, url, params, timeout):
        self.requests.append(params["file_number"])
        return FakeResponse([{"file_number": n, "receipt_date": "2024-02-05T00:00:00"} for n in params["file_number"]])


def test_fetch_skips_cached_and_negative_numbers(tmp_path):
    cache = tmp_path / "filings.jsonl"
    cache.write_text(json.dumps({"file_number": 10}) + "\n")
    client = FakeClient()
    found = filings.fetch_filings(["10", "11", "-5", "12"], "key", cache, pause=0, client=client)
    assert client.requests == [[11, 12]]
    assert found == {10, 11, 12}
    out = filings.write_parquet(cache, tmp_path / "filings.parquet")
    assert out.exists()
