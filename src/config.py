from dataclasses import dataclass, asdict
import hashlib
import json
from urllib.parse import urlsplit, urlunsplit

BRANDENBURG = "https://isk.geobasis-bb.de/ows/boris_wfs"
NRW = "https://www.wfs.nrw.de/immobilien/wfs_nw_boris"


@dataclass(frozen=True)
class Source:
    label: str = "Brandenburg — development source"
    url: str = BRANDENBURG
    layer: str = "br:BR_Bodenrichtwert"
    id_field: str = "__feature_id__"
    date_field: str = "stichtag"
    value_field: str = "bodenrichtwert"
    name_field: str = "bodenrichtwertzoneName"
    geometry_layer: str = "br:BR_BodenrichtwertFlaeche"
    geometry_link: str = "gehoertZu"
    filter_field: str = "br:stichtag"
    filter_value: str = "2026-01-01"
    sort_field: str = ""
    output_format: str = ""
    fallback_crs: str = ""
    geojson_crs: str = "EPSG:4326"

    def __post_init__(self):
        parts = urlsplit(self.url.strip())
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise ValueError("Enter a complete HTTP(S) WFS URL")
        if parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError(
                "Use the base endpoint without credentials, query parameters or fragments"
            )
        if not self.layer.strip():
            raise ValueError("Layer name is required")
        object.__setattr__(
            self,
            "url",
            urlunsplit(
                (
                    parts.scheme.lower(),
                    parts.netloc.lower(),
                    parts.path.rstrip("/"),
                    "",
                    "",
                )
            ),
        )

    @property
    def key(self):
        # Label changes must not create duplicate database sources.
        text = self.url + "|" + self.layer
        return hashlib.sha256(text.encode()).hexdigest()[:24]

    def as_dict(self):
        return asdict(self)

    @property
    def signature(self):
        return hashlib.sha256(
            json.dumps(self.as_dict(), sort_keys=True).encode()
        ).hexdigest()
