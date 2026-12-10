import json
c = json.load(open("config/config.json"))
c.setdefault("batch", {})["parallel"] = 3
json.dump(c, open("config/config.json", "w"), indent=2)
print("parallel:", c["batch"]["parallel"])
