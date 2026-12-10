import json
c = json.load(open("config/config.json"))
c["batch"]["parallel"] = 1
json.dump(c, open("config/config.json", "w"), indent=2)
print("parallel:", c["batch"]["parallel"])
