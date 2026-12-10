import json, urllib.request
# find the debug port of the newest chrome via its DevToolsActivePort
import glob, os
cands = []
for p in glob.glob(os.path.expanduser("~\\AppData\\Local\\Google\\Chrome\\User Data\\*\\DevToolsActivePort")) + \
         glob.glob(os.path.join(os.path.dirname(__import__("seleniumbase").__file__), "**", "DevToolsActivePort"), recursive=True):
    cands.append(p)
print(cands[:3])
