"""Create fresh simulation users. No checkout or Gemini calls."""
import argparse
import httpx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base",default="http://127.0.0.1:8000")
    args = parser.parse_args()
    with httpx.Client(base_url=args.base,timeout=90) as client:
        def register(allergens):
            profile=dict(diet="veg",allergens=allergens,city="Bengaluru",budget=500)
            r = client.post("/api/eval/token",json=profile)
            r.raise_for_status()
            return {"Authorization":"Bearer "+r.json()["token"]}

        host, guest, blocked = register([]),register([]),register(["gluten"])
        key = client.post("/api/groups",headers=host,json={}).raise_for_status().json()["invite"]

        def request(headers,action="view",version=None,dish=None,expect=200):
            payload=dict(invite=key,action=action,version=version,dish_id=dish,query="Pani Puri")
            r=client.post("/api/groups/draft",headers=headers,json=payload)
            if r.status_code != expect:
                raise RuntimeError(f"{action} expected HTTP {expect}, received {r.status_code}")
            print("[PASS]",action,r.status_code)
            return r.json()

        start=request(host)
        version=start["version"]
        dish="D2707"
        if not any(item["id"]==dish for item in start["menu"]):
            raise RuntimeError("Pani Puri D2707 is unavailable. Check the seed and opening hours.")
        request(blocked,"add",version,dish,409)
        added=request(guest,"add",version,dish)
        v=added["version"]
        request(host,"transfer",version,expect=409)
        request(guest,"transfer",v,expect=403)
        request(host,"remove",v,dish,403)
        result=request(host,"add",v,dish)
        v=result["version"]
        moved=request(host,"transfer",v)["cart"]
        if moved["item_count"]!=2 or moved["items"][0]["dish"]["id"]!=dish:
            raise RuntimeError("Unexpected transferred meal")
        request(host,"transfer",v,expect=404)
        if client.get("/api/cart",headers=guest).raise_for_status().json()["item_count"]:
            raise RuntimeError("Guest personal cart modified")
        print("[PASS] Group meal transferred once. No order placed.")


if __name__=="__main__":
    main()
