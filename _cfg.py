import json
c = json.load(open("config/config.json"))
c["course"]["handover"] = False
json.dump(c, open("config/config.json", "w"), indent=2)
print("handover:", c["course"]["handover"])
