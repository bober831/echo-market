def get_value(item,dotted):
    value=item
    for part in dotted.split('.'):
        if not isinstance(value,dict) or part not in value: return None
        value=value[part]
    return value

def matches(item,criteria):
    for raw,expected in criteria.items():
        key,op=raw,'eq'
        for suffix,name in [('__min','min'),('__max','max'),('__in','in'),('__not_in','not_in'),('__contains','contains'),('__not','not')]:
            if raw.endswith(suffix): key,op=raw[:-len(suffix)],name; break
        actual=get_value(item,key)
        if actual is None: return False
        try:
            if op=='min' and float(actual)<float(expected): return False
            if op=='max' and float(actual)>float(expected): return False
            if op=='in' and actual not in expected: return False
            if op=='not_in' and actual in expected: return False
            if op=='contains' and str(expected).casefold() not in str(actual).casefold(): return False
            if op=='not' and actual==expected: return False
            if op=='eq' and isinstance(expected,list) and actual not in expected: return False
            if op=='eq' and not isinstance(expected,list) and actual!=expected and str(actual)!=str(expected): return False
        except (TypeError,ValueError): return False
    return True
