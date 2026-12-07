"""CycloneDX 1.6 inventory from the committed Python lockfile (not a license audit)."""
import json
import tomllib
import uuid
from datetime import UTC, datetime
from pathlib import Path

root=Path(__file__).resolve().parents[1]
lock=tomllib.loads((root/'backend/uv.lock').read_text())
packages=[p for p in lock['package'] if p['name']!='lantern']
references={p['name']:f"pkg:pypi/{p['name']}@{p['version']}" for p in packages}
components=[{'type':'library','name':p['name'],'version':p['version'],'bom-ref':references[p['name']],
             'purl':references[p['name']]} for p in packages]
dependencies=[{'ref':references[p['name']],'dependsOn':sorted({references[d['name']] for d in p.get('dependencies',[]) if d['name'] in references})} for p in packages]
result={'bomFormat':'CycloneDX','specVersion':'1.6','serialNumber':'urn:uuid:'+str(uuid.uuid4()),'version':1,
        'metadata':{'timestamp':datetime.now(UTC).isoformat(),'component':{'type':'application','name':'Lantern','version':'0.1.0'}},
        'components':components,'dependencies':dependencies}
out=root/'.local/security'
out.mkdir(parents=True, exist_ok=True)
(out/'sbom.json').write_text(json.dumps(result,indent=2))
print(f'Wrote lockfile inventory with {len(components)} components, including development/platform dependencies. License review is separate.')
