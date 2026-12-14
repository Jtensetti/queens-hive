"""Private per-tab Web Storage bridge. Origin comes from the HTTPS transport."""
from session_cookies import site_key


def validate_areas(data):
    # Reject the entire snapshot on either invalid area. Do not copy renderer
    # diagnostics, an origin, or an arbitrary dict back to the native tab.
    if not isinstance(data, dict) or set(data) != {"local", "session"}:
        raise ValueError("Invalid storage data.")
    for rows in data.values():
        if not isinstance(rows, list) or len(rows) > 128:
            raise ValueError("Invalid storage area.")
        remaining, keys = 16384, set()
        for pair in rows:
            if (not isinstance(pair, list) or len(pair) != 2 or
                    not all(isinstance(s, str) for s in pair) or pair[0] in keys):
                raise ValueError("Invalid storage entry.")
            keys.add(pair[0])
            try:
                remaining -= sum(len(s.encode("utf-16-le")) // 2 for s in pair)
            except UnicodeEncodeError:
                raise ValueError("Invalid storage string.") from None
            if remaining < 0:
                raise ValueError("Invalid storage size.")
    return data


class WebStorage:
    def __init__(self, address, seed=None):
        self.site = site_key(address)
        self.areas = {"local": [], "session": []}
        self.dirty = False
        if isinstance(seed, dict) and self.accepts(address) and seed.get("site") == self.site:
            self.areas = validate_areas({k:v for k,v in seed.items() if k != "site"})

    def accepts(self, address):
        return self.site.startswith("https://") and site_key(address) == self.site

    def capture(self, realm):
        update = realm.command({"op":"storage"})
        if update is not None:
            self.areas = validate_areas(update)
            self.dirty = True

    def next_document(self, address):
        if not self.accepts(address):
            return None
        # A capture replaces the whole pair of areas. Give the next document
        # the same initial values but its own pending update.
        other = WebStorage(address)
        other.areas = self.areas
        return other

    def take(self):
        if self.dirty:
            self.dirty = False
            return {"site":self.site, **self.areas}
