"""Translate a user's submit activation into a bounded same-origin HTML form request."""
from dataclasses import dataclass
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
from transport import origin


def _form_owner(tree, i):
    attrs = tree.dom[i][2]
    if "form" in attrs:
        j = tree.ids.get(attrs["form"])
        return j if j is not None and tree.dom[j][1]=="form" else None
    return next((j for j in reversed(tree.nodes[i]["path"][:-1]) if tree.nodes[j]["tag"]=="form"),None)


def enabled(tree, i):
    attrs = tree.dom[i][2]
    if i in tree.template_content or "disabled" in attrs:
        return False
    path = tree.nodes[i]["path"]
    for parent, child in zip(path, path[1:]):
        tag = tree.dom[parent][1]
        if tag=="datalist":
            return False
        # A disabled fieldset exempts only descendants of its first legend.
        # Apply this for each ancestor, even to controls with an explicit form.
        if tag=="fieldset" and "disabled" in tree.dom[parent][2]:
            if tree.dom[child][1]!="legend":
                return False
            first = next(j for j in tree.nodes[parent]["children"] if tree.dom[j][1]=="legend")
            if child!=first:
                return False
    return True


def form_index(tree, i):
    """Resolve the target for a control that can participate in submission."""
    return _form_owner(tree,i) if enabled(tree,i) else None


def radio_group(tree, i):
    name = tree.dom[i][2].get("name")
    return (_form_owner(tree,i),name) if name else None


def checked_controls(tree):
    """Only the last default in each named group wins, even when disabled."""
    checked, groups = set(), {}
    for i,kind in tree.toggles.items():
        if "checked" not in tree.dom[i][2]:
            continue
        if kind=="radio" and (group := radio_group(tree,i)):
            groups[group] = i
        else:
            checked.add(i)
    checked.update(groups.values())
    return checked


def toggle(tree, i):
    """Update an unscripted document locally, independently of form submission."""
    if i not in tree.toggles or not enabled(tree,i):
        return
    attrs = tree.dom[i][2]
    if tree.toggles[i]=="checkbox":
        if "checked" in attrs:
            del attrs["checked"]
            return
    elif (group := radio_group(tree,i)):
        for j,kind in tree.toggles.items():
            if kind=="radio" and radio_group(tree,j)==group:
                tree.dom[j][2].pop("checked",None)
    attrs["checked"] = ""


def submitter(tag, attrs):
    return "disabled" not in attrs and ((tag=="button" and attrs.get("type","submit").lower()=="submit") or
                                       (tag=="input" and attrs.get("type","").lower()=="submit"))


def action(tree, form, address, button=None, *, allow_search_alias=False):
    attrs = tree.dom[form][2]
    button = button or {}
    method = button.get("formmethod",attrs.get("method","get")).lower()
    raw = button.get("formaction",attrs.get("action",""))
    url = urljoin(tree.base,raw) if raw else address
    source, destination = origin(address), origin(url)
    alias = allow_search_alias and method=="get" and source[1]==443 and destination==("www."+source[0],443)
    if method not in ("get","post") or (destination!=source and not alias):
        raise ValueError("Formuläret måste skickas till samma HTTPS-ursprung.")
    if button.get("formenctype",attrs.get("enctype","application/x-www-form-urlencoded")).lower()!="application/x-www-form-urlencoded":
        raise ValueError("Formulärets kodning stöds inte.")
    return method,url


@dataclass(frozen=True)
class SearchTarget:
    form: int
    url: str
    name: str

    def request(self, value):
        return _encode("get", self.url, [(self.name, value)])[0]


def implicit_searches(tree, address):
    """Only one named, editable search control. No guessed submitter or hidden data."""
    owners = {}
    for i,(_,tag,attrs,_) in enumerate(tree.dom):
        if tag not in ("input","button","textarea","select","object") or i in tree.template_content:
            continue
        form = _form_owner(tree,i)
        if form is not None:
            # Count external, hidden and disabled buttons too. A missing
            # painted button does not mean that the form has no submitter.
            owners[form] = None if form in owners else i
    searches = {}
    for form,i in owners.items():
        if i is None or i in tree.inactive or form in tree.inactive or not enabled(tree,i):
            continue
        ref,tag,field,_ = tree.dom[i]
        parent,_,attrs,_ = tree.dom[form]
        if (tag!="input" or field.get("type","").lower()!="search" or not field.get("name")
                or "readonly" in field or "dirname" in field or "pattern" in field
                or any(tree.nodes[j]["hidden"] for j in tree.nodes[i]["path"])
                or attrs.get("target","").lower() not in ("","_self")
                or attrs.get("accept-charset","utf-8").lower()!="utf-8"):
            continue
        try:
            method,url = action(tree,form,address)
        except ValueError:
            continue
        if method=="get":
            searches[ref] = SearchTarget(parent,url,field["name"])
    return searches


def request(tree, form, clicked, address, values, *, allow_search_alias=False):
    _, tag, attrs, _ = tree.dom[clicked]
    if not submitter(tag,attrs) or form_index(tree,clicked)!=form:
        raise ValueError("Knappen kan inte skicka formuläret.")
    method,url = action(tree,form,address,attrs,allow_search_alias=allow_search_alias)
    checked = checked_controls(tree)
    pairs = []
    for i,(ref,tag,attrs,_) in enumerate(tree.dom):
        name = attrs.get("name")
        if not name or tag not in ("input","button") or form_index(tree,i)!=form:
            continue
        kind = attrs.get("type","text" if tag=="input" else "submit").lower()
        if kind in ("file","reset","image","button") or (kind=="submit" and i!=clicked):
            continue
        if kind in ("radio","checkbox") and i not in checked:
            continue
        if origin(url)!=origin(address) and (tag!="input" or kind!="search" or pairs or str(ref) not in values):
            raise ValueError("Endast ett manuellt sökord kan skickas till www-adressen.")
        if kind=="password" and method!="post":
            raise ValueError("Lösenord kräver POST över HTTPS.")
        pairs.append((name,values.get(str(ref),attrs.get("value","on" if kind in ("radio","checkbox") else ""))))
    return _encode(method,url,pairs)


def _encode(method,url,pairs):
    data = urlencode(pairs)
    if len(data)>65536:
        raise ValueError("Formuläret är för stort.")
    if method=="post":
        return url,data.encode("ascii")
    p=urlsplit(url)
    return urlunsplit((p.scheme,p.netloc,p.path,data,p.fragment)),None


def submit_label(attrs, children):
    """Use the accessible name when the only content is an unpainted icon."""
    name = attrs.get("aria-label", "").strip() or attrs.get("title", "").strip()
    if not name:
        return ""

    def has_content(items):
        for item in items:
            if isinstance(item, str):
                if item.strip():
                    return True
                continue
            _, tag, attributes, nested = item
            if tag in ("svg", "script", "style", "template", "canvas") or "hidden" in attributes:
                continue
            if tag in ("img", "input") or has_content(nested):
                return True
        return False

    return "" if has_content(children) else " ".join(name.split())[:128]
