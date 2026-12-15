"""Small, bounded subset of sibling selectors for vertical spacing."""
import re
from css_declarations import declarations

_NAME = r"[a-zA-Z_][a-zA-Z0-9_-]*"
_PAIR = r"(?P<pair>\*\s*\+\s*\*|:not\(\[hidden\]\)\s*~\s*:not\(\[hidden\]\))"
_SELECTOR = re.compile(
    rf"(?:\.(?P<scope>{_NAME})\s+)?(?P<group>:is\(\s*)?\.(?P<parent>{_NAME})\s*>\s*"
    + _PAIR + r"(?(group)\s*\))", re.ASCII)
_LENGTH = r"(?:[0-9]{1,4}(?:\.[0-9]{1,4})?|\.[0-9]{1,4})(?:rem|px)"
_DIRECT = re.compile(rf"margin-top\s*:\s*({_LENGTH}|0)\s*;?", re.ASCII | re.I)
# A local zero makes the complementary margins length * (1 - 0) and
# length * 0. Require the complete expression and the same variable twice.
_FORWARD = re.compile(
    rf"(--{_NAME})\s*:\s*0\s*;\s*margin-top\s*:\s*calc\(\s*({_LENGTH})\s*\*\s*"
    r"calc\(\s*1\s+-\s+var\(\s*\1\s*\)\s*\)\s*\)\s*;\s*"
    r"margin-bottom\s*:\s*calc\(\s*\2\s*\*\s*var\(\s*\1\s*\)\s*\)\s*;?", re.ASCII)
_OVERRIDE = re.compile(r"(?:^|;)\s*(?:all|margin(?:-top|-block(?:-start)?)?)\s*:", re.ASCII | re.I)
_ADJACENT = re.compile(
    rf"(?:(?P<scope_tag>{_NAME})?(?P<scope_class>\.{_NAME})?"
    rf"(?::not\(\.(?P<scope_not>{_NAME})\))?\s+)?"
    rf"\.(?P<previous>{_NAME})\s*\+\s*\*", re.ASCII)
_VAR = re.compile(
    rf"var\(\s*(--{_NAME})\s*(?:,\s*([+-]?{_LENGTH}))?\s*\)", re.ASCII | re.I)
_SIGNED_LENGTH = re.compile(rf"([+-]?(?:[0-9]{{1,4}}(?:\.[0-9]{{1,4}})?|\.[0-9]{{1,4}}))(rem|px)", re.ASCII | re.I)
_NUMBER = re.compile(r"[+-]?(?:[0-9]{1,4}(?:\.[0-9]{1,4})?|\.[0-9]{1,4})", re.ASCII)


def _logical_pixels(value, variables):
    """Resolve one bounded product used by logical block spacing."""
    important = re.search(r"!\s*important\s*$",value,re.ASCII | re.I)
    value = value[:important.start()].strip() if important else value.strip()

    def variable(match):
        raw = variables.get(match[1],match[2] or "")
        return raw.strip() if isinstance(raw,str) and len(raw)<=32 else ""

    value = _VAR.sub(variable,value)
    if value.lower().startswith("calc(") and value.endswith(")"):
        value = value[5:-1].strip()
    elif "*" in value:
        return None
    elif _NUMBER.fullmatch(value) and float(value)==0:
        return 0.0,bool(important)
    terms = [term.strip() for term in value.split("*")]
    if not terms or len(terms)>4 or any(not term for term in terms):
        return None
    result = 1.0
    length = False
    for term in terms:
        if match := _SIGNED_LENGTH.fullmatch(term):
            if length:
                return None
            length = True
            result *= float(match[1]) * (16 if match[2].lower()=="rem" else 1)
        elif _NUMBER.fullmatch(term):
            result *= float(term)
        else:
            return None
    if not length or not -2048 <= result <= 2048:
        return None
    return result,bool(important)


class SiblingSpacing:
    """Collect active rules, then inspect direct children of matching parents."""
    def __init__(self):
        self.by_class = {}
        self.after_class = {}
        self.count = 0

    def add(self, header, body, variables=None, *, order=None):
        if (self.count > 128 or ("+" not in header and "~" not in header)
                or len(header)>256 or len(body)>512):
            return
        variables = variables or {}
        order = self.count if order is None else order
        adjacent = _ADJACENT.fullmatch(header)
        if adjacent:
            resolved = None
            for item in declarations(body):
                key,_,value = item.partition(":")
                if key.strip().lower() not in ("margin-block-start","margin-top") or len(value)>256:
                    continue
                candidate = _logical_pixels(value,variables)
                if candidate and (not resolved or candidate[1]>=resolved[1]):
                    resolved = candidate
            if resolved is None:
                return
            px,important = resolved
            scope_class = (adjacent["scope_class"] or "").removeprefix(".")
            specificity = 10 + int(bool(adjacent["scope_tag"])) + 10*bool(scope_class) + 10*bool(adjacent["scope_not"])
            priority = (important,specificity,order)
            self.after_class.setdefault(adjacent["previous"],[]).append(
                (adjacent["scope_tag"],scope_class,adjacent["scope_not"],priority,px))
            self.count += 1
            return
        if ">" not in header:
            return
        match = _SELECTOR.fullmatch(header)
        if not match:
            return
        if direct := _DIRECT.fullmatch(body.strip()):
            length, variable = direct[1].lower(), None
        elif forward := _FORWARD.fullmatch(body.strip()):
            variable, length = forward.groups()
        elif _OVERRIDE.search(body):
            # A competing margin in an unsupported form must not leave
            # an earlier spacing declaration in force.
            length, variable = "0", None
        else:
            return
        px = float(length[:-3])*16 if length.endswith("rem") else float(length.removesuffix("px"))
        if px>2048:
            px = 0
        scope = match["scope"]
        exclude_hidden = "~" in match["pair"]
        # Use the same cascade key as direct adjacent rules. These supported
        # declarations are never important; each class and :not() contributes
        # class specificity, followed by source order.
        # Both :not([hidden]) compounds contribute attribute specificity.
        priority = (False,10 + 10*bool(scope) + 20*exclude_hidden,order)
        self.count += 1
        self.by_class.setdefault(match["parent"],[]).append(
            (scope, bool(match["group"]), exclude_hidden, priority, variable, px))

    def resolve(self, nodes, offsets=None):
        if (not self.by_class and not self.after_class) or self.count>128:
            return {}
        remaining = 32768
        winners = {}
        for parent in nodes:
            children = parent["children"]
            if len(children)<2:
                continue
            for name in set(parent["classes"]):
                for scope,group,exclude_hidden,priority,variable,px in self.by_class.get(name,()):
                    remaining -= len(children) + len(parent["path"])
                    if remaining<0:
                        return {}
                    # In .outer :is(.stack > ...), the target is the child,
                    # so .outer and .stack may match the same element.
                    if scope:
                        ancestors = parent["path"] if group else parent["path"][:-1]
                        if not any(scope in nodes[j]["classes"] for j in ancestors):
                            continue
                    previous = False
                    for i in children:
                        child = nodes[i]
                        if exclude_hidden and child["hidden"]:
                            continue
                        if previous and not child["hidden"] and (i not in winners or priority>winners[i][0]):
                            winners[i] = priority,variable,px
                        previous = True

            for position in range(1,len(children)):
                previous = nodes[children[position-1]]
                target = nodes[children[position]]
                for name in set(previous["classes"]):
                    for scope_tag,scope_class,scope_not,priority,px in self.after_class.get(name,()):
                        remaining -= len(target["path"])
                        if remaining<0:
                            return {}
                        ancestors = (nodes[j] for j in target["path"][:-1])
                        if scope_tag or scope_class or scope_not:
                            if not any((not scope_tag or node["tag"]==scope_tag.lower()) and
                                       (not scope_class or scope_class in node["classes"]) and
                                       (not scope_not or scope_not not in node["classes"])
                                       for node in ancestors):
                                continue
                        i = children[position]
                        if not target["hidden"] and (i not in winners or priority>winners[i][0]):
                            winners[i] = priority,None,px

        result = {}
        offsets = offsets or {}
        for i,(priority,variable,px) in winners.items():
            if i in offsets and offsets[i][0]>=priority:
                continue
            inline = nodes[i]["style"]
            if not px and i not in offsets:
                continue
            if inline and ("/*" in inline or "\\" in inline or (variable and variable in inline)
                           or (_OVERRIDE.search(inline) and (not priority[0] or i not in offsets))):
                continue
            result[i] = px
        return result
