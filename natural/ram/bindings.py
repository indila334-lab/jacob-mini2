"""Temporary, exact light names for the private trial. No persistent edits."""
import re

# Never infer a device ID, room or target from an ordinal or from fuzzy STT.
# Original hand-entered names have priority. The agent still requires a whole
# explicit on/off request and uses its original, independently pinned IDs.
RESERVED = {'лампу','лампочку','подсветку','лампу и подсветку','лампочку и подсветку',
            'подсветку и лампу','обе подсветки','две подсветки','первую подсветку',
            'вторую подсветку','свет','всё','все','все лампы','все устройства'}
GROUP_FORMS = [('кухня','кухню','свет на кухне','на кухне','кухня свет','свет на кухню','на кухню'),
               ('люстра','люстру','свет люстры'),
               ('коридор','свет в коридоре','в коридоре','коридор свет')]
WORD = re.compile(r'[а-яёa-z0-9][а-яёa-z0-9 -]{0,62}')


def forms(name):
    """Only finite variants of a bound label, never substring matching."""
    if not isinstance(name,str):
        return set()
    name=' '.join(name.lower().split())
    if not WORD.fullmatch(name) or name in RESERVED:
        return set()
    for equivalents in GROUP_FORMS:
        if name in equivalents:
            return set(equivalents)
    parts=name.split()
    if not 1<=len(parts)<=2 or not all(re.fullmatch('[а-яё-]{2,}',p) for p in parts):
        return set()
    if any(w in ('не','ни','или','все','всё','включи','выключи','отключи','пожалуйста') for w in parts):
        return set()
    result={name}
    if len(parts)==1:
        if name.endswith(('очка','тина')):
            result.add(name[:-1]+'у')
    else:
        for a,b in (parts,parts[::-1]):
            pairs=[]
            if a.endswith('ая') and b.endswith('а'):
                pairs=[(a,b),(a[:-2]+'ую',b[:-1]+'у')]
            elif a.endswith('ую') and b.endswith('у'):
                pairs=[(a,b),(a[:-2]+'ая',b[:-1]+'а')]
            elif a.endswith(('ый','ий','ой')) and re.search(r'[бвгджзклмнпрстфхцчшщ]$',b):
                ending='его' if a.endswith('ий') and not a.endswith(('гий','кий','хий')) else 'ого'
                pairs=[(a,b),(a[:-2]+ending,b+'а')]
            elif a.endswith(('его','ого')) and b.endswith('а'):
                pairs=[(a,b)]
            if pairs:
                for x,y in pairs:
                    result.update((x+' '+y, y+' '+x))
                break
    return {v for s in result for v in (s,s.replace('ё','е')) if WORD.fullmatch(v) and v not in RESERVED}


def name_updates(lights, words, inventory):
    # The discovery endpoint supplies spellings only. All selected groups
    # keep their original members. Ambiguous forms never become new commands.
    candidates={}
    def add(role,label):
        for alias in forms(label):
            candidates.setdefault(alias,set()).add(role)
    for label,role in words.items():
        add(role,label)
    # Only import names of explicitly selected single lights (the two strips).
    # In particular, never promote a group's individual members to new targets.
    devices=inventory.get('devices',[])
    if not isinstance(devices,list):
        devices=[]
    for role in ('backlight','backlight2'):
        refs=lights.get(role,[])
        if len(refs)!=1 or not refs[0]['type'].startswith('devices.types.light'):
            continue
        selected=[d for d in devices if isinstance(d,dict) and d.get('id')==refs[0]['id']]
        if len(selected)==1 and selected[0].get('type')==refs[0]['type']:
            add(role,selected[0].get('name'))
    result={}
    ambiguous=0
    for alias,roles in sorted(candidates.items()):
        if alias in words:
            continue
        if len(roles)!=1:
            ambiguous+=1
            continue
        result[alias]=next(iter(roles))
    return result,ambiguous
