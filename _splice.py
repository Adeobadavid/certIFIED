import io, os, sys

base = os.path.dirname(os.path.abspath(__file__))
wf = os.path.join(base, 'automation', 'workflow.py')
newf = os.path.join(base, '_new_stage_sequential.py')

with io.open(wf, 'r', encoding='utf-8', newline='') as f:
    text = f.read()
with io.open(newf, 'r', encoding='utf-8', newline='') as f:
    new = f.read()

nl = '\r\n' if '\r\n' in text else '\n'
lines = text.split(nl)

# locate the method start and end
start = None
for idx, ln in enumerate(lines):
    if ln.strip().startswith('async def _stage_sequential(self, stop_event)'):
        start = idx
        break
if start is None:
    print('method start not found')
    sys.exit(1)

end = None
for idx in range(start, len(lines)):
    if lines[idx].strip().startswith('def _item_for_url(self, url: str):'):
        end = idx
        break
if end is None:
    print('method end not found')
    sys.exit(1)

# the blank lines between the two methods belong to neither
tail = lines[end:]
while tail and tail[0].strip() == '':
    tail.pop(0)

block = new.replace('\r\n', '\n').rstrip('\n').split('\n')

out = lines[:start] + block + ['', ''] + tail
result = nl.join(out)
with io.open(wf, 'w', encoding='utf-8', newline='') as f:
    f.write(result)
print('replaced lines %d..%d with %d new lines' % (start + 1, end, len(block)))
