"""Check API names and documented sides against a local ModSDK wiki checkout."""
import ast
from pathlib import Path
import re
import sys

def audit(root):
    index={}
    for folder in ['接口','事件']:
        for path in (root/folder).rglob('*.md'):
            for section in re.split(r'(?m)^## +',path.read_text(encoding='utf8'))[1:]:
                name,_,body=section.partition('\n')
                if path.stem=='索引':
                    continue
                index.setdefault(name.strip(),[]).append(body)
    src=Path(__file__).parent/'behavior_pack'/'DioramaScripts'
    calls=set()
    for mod in ('client','server','live','accelerated','stream','atlas','detail','mapping','renderer','modMain'):
        tree=ast.parse((src/(mod+'.py')).read_text(encoding='utf8'))
        for n in ast.walk(tree):
            if not isinstance(n,ast.Call) or not isinstance(n.func,ast.Attribute):
                continue
            name=n.func.attr
            if not name[0].isupper() or name.startswith('Create') and name not in ('CreateChildControl','CreateUI'):
                continue
            if mod=='modMain' and name!='RegisterSystem':
                continue
            side='服务端' if mod=='server' or mod=='modMain' and n.func.value.id=='server' else '客户端'
            calls.add((side,name))
    calls.update(('客户端',n) for n in ('GetEngineVersion','GetMinecraftVersion','GetSize','GetPosition','UiInitFinished'))
    calls.update(('服务端',n) for n in ('DestroyBlockEvent','EntityPlaceBlockAfterServerEvent','PlayerDieEvent','OnScriptTickServer'))
    missing=[]
    for side,name in sorted(calls):
        if not any(side in section[:120] for section in index.get(name,[])):
            missing.append((side,name))
    print('Side/name pairs:',len(calls),'unresolved:',missing)
    return missing

if __name__=='__main__':
    sys.exit(bool(audit(Path(sys.argv[1])/'docs/mcdocs/1-ModAPI')))
