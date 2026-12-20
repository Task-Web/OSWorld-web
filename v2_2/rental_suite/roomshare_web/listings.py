"""Public housing listing projection for Roomshare and housing sites."""


def visible_ads(store, site: str) -> list[dict]:
    return [
        dict(
            {k: v for k, v in row.items() if k != "unit"},
            url=f"http://{site}.rental.test/listing/{row['id']}",
        )
        for row in store.all("ad")
        if row["site"] == site
    ]
