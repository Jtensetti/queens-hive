"""Small, bounded subset of sibling selectors for vertical spacing."""
import re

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


class SiblingSpacing:
    """Collect active rules, then inspect direct children of matching parents."""
    def __init__(self):
        self.by_class = {}
        self.count = 0

    def add(self, header, body):
        if (self.count > 128 or ">" not in header or ("+" not in header and "~" not in header)
                or len(header)>256 or len(body)>512):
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
        priority = (1 + bool(scope) + 2*exclude_hidden, self.count)
        self.count += 1
        self.by_class.setdefault(match["parent"],[]).append(
            (scope, bool(match["group"]), exclude_hidden, priority, variable, px))

    def resolve(self, nodes):
        if not self.by_class or self.count>128:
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

        result = {}
        for i,(_,variable,px) in winners.items():
            inline = nodes[i]["style"]
            if not px or (inline and (_OVERRIDE.search(inline) or "/*" in inline
                                     or "\\" in inline or (variable and variable in inline))):
                continue
            result[i] = px
        return result
