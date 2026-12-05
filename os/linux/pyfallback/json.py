"""json.py (DU PHONG) - chi dung khi Python tren board THIEU json that.
refmodel chi can json de tinh config_hash (khong dung khi giai ma), nen chi co dumps don gian."""


def dumps(obj, sort_keys=False, separators=(", ", ": "), **kw):
    item_sep, key_sep = separators
    if isinstance(obj, dict):
        keys = sorted(obj) if sort_keys else list(obj)
        return "{" + item_sep.join(dumps(str(k)) + key_sep + dumps(obj[k], sort_keys, separators) for k in keys) + "}"
    if isinstance(obj, (list, tuple)):
        return "[" + item_sep.join(dumps(x, sort_keys, separators) for x in obj) + "]"
    if obj is True:
        return "true"
    if obj is False:
        return "false"
    if obj is None:
        return "null"
    if isinstance(obj, str):
        return '"' + obj.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return repr(obj)


def loads(s, **kw):
    raise NotImplementedError("json du phong khong co loads")
