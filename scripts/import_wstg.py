import csv
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

import httpx

url='https://codeload.github.com/OWASP/wstg/zip/refs/tags/v4.2'
root=Path(__file__).resolve().parents[1]/'.local/security'
response=httpx.get(url,timeout=60,follow_redirects=True)
response.raise_for_status()
rows=[]
with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
    for name in archive.namelist():
        if '/document/4-Web_Application_Security_Testing/' not in name or not name.endswith('.md'):
            continue
        text=archive.read(name).decode('utf-8')
        matches=re.findall(r'WSTG-[A-Z]{4}-\d{2}',text)
        if not matches:
            continue
        # The scenario's own ID occurs in its early identifier section.
        header=text[:1500]
        identity=re.search(r'WSTG-[A-Z]{4}-\d{2}',header)
        title=re.search(r'^#\s+(.+)',text,re.M)
        if not identity or not title:
            continue
        path=name.split('/document/',1)[1]
        rows.append({'id':identity.group().replace('WSTG-','WSTG-v42-',1),'title':title.group(1),
                     'source':'https://github.com/OWASP/wstg/blob/v4.2/document/'+path,
                     'status':'not assessed','applicability':'review required','implementation':'','evidence':''})
root.mkdir(parents=True, exist_ok=True)
(root/'references').mkdir(exist_ok=True)
unique={r['id']:r for r in rows}
rows=sorted(unique.values(),key=lambda r:r['id'])
if len(rows)<80:
    raise SystemExit(f'Unexpectedly incomplete inventory ({len(rows)} scenarios); inspect source')
with (root/'wstg-v4.2-matrix.csv').open('w',newline='',encoding='utf-8') as out:
    w=csv.DictWriter(out,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
(root/'references/wstg-provenance.json').write_text(json.dumps({'url':url,'sha256':hashlib.sha256(response.content).hexdigest(),'scenarios':len(rows),'license':'OWASP WSTG CC BY-SA 4.0; see upstream repository'},indent=2))
print(f'Imported {len(rows)} versioned WSTG scenarios, all not assessed.')

