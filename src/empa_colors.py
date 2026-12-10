"""Colour scheme for all project figures.

Scenario, site and input colours and the plot style follow the "boxy_light"
theme of aquarel (github.com/lgienapp/aquarel, themes/boxy_light.json), with
S3's red darkened for colour-blind readers (option "C1", chosen by Bea
10 Dec 2026). Carriers, QUAL and colormaps stay on the Okabe-Ito set from
the "scientific" theme (9 Dec): boxy_light has only 4 colours. HUE maps each
role (red, blue, ...) to an Okabe-Ito colour; scenarios, inputs, carriers,
QUAL and the colormaps are built from HUE. Colormap names keep the "empa_"
prefix so existing code keeps working.

Until 9 Dec everything was built from the Empa anchors (ANCHOR, kept for
reference). They come from the Empa PowerPoint theme (ThemeEmpa.thmx / ThemeEmpa2.thmx):
colour scheme "Empa" (accents 1-6), the older scheme "Empa_Farben", and the
orange used on the template slides. All other colours are derived from these
anchors in the OKLab colour space (Ottosson 2020), where equal steps in
lightness look equal.

Which colour for what
---------------------
SCENARIO             S1, S2, S3: one hue each (aquarel boxy_light)
SCENARIO_TEXT        same hues, darker: titles and labels written in scenario colour
scenario_site_color  scenario x site: scenario hue, site lightness
SITE                 inputs that are the same in all scenarios (weather,
                     demand, tariffs): Okabe-Ito reddish purple, site lightness
CARRIER              energy carriers, only in energy-flow figures (never
                     together with scenario colours: the hues overlap)
QUAL, QUAL_PAIRED    any other unordered categories
cmap "empa_<hue>"    one quantity, magnitude (single hue, light -> dark)
cmap "empa_heat"     temperatures, heat (dark -> warm -> light)
cmap "empa_cool"     cooling (dark navy -> blue -> sky blue -> pale)
cmap "empa_div"      signed values around 0 (deficit vs surplus)
cmap "empa_div_cvd"  same, safest for colour-blind readers (blue vs orange)

Site identity in line plots (besides lightness)
-----------------------------------------------
"extremes" (default)  marker only at the series max and min:
                      Zurich filled, Lausanne ring, Lugano half-filled
"labels"              no markers, site name written at the line end

Colour-blind checks (simulation of protan/deutan/tritan vision, OKLab dE):
SCENARIO worst pair 11.9 (tritan), CARRIER worst pair 7.5 (Machado 2009 simulation,
severity 1); QUAL first five colours all pairs >= 8.4 (tritan; >= 11 protan/deutan).
"""

from __future__ import annotations

import numpy as np
from cycler import cycler
from matplotlib import font_manager
from matplotlib.colors import LinearSegmentedColormap, ListedColormap, to_hex, to_rgb

# =====================================================================
# Anchors (Empa theme)
# =====================================================================
ANCHOR = {
    "red": "#BE0000",     # scheme "Empa", accent 1 (signature colour)
    "navy": "#03324C",    # "Empa" accent 2
    "green": "#47645A",   # "Empa" accent 3
    "violet": "#525686",  # "Empa" accent 4
    "blue": "#5088B2",    # "Empa" accent 5
    "grey": "#959595",    # "Empa" accent 6
    "orange": "#FBAE40",  # used on the Empa template slides
    "olive": "#C0BC00",   # scheme "Empa_Farben", accent 6
    "brown": "#5C2E00",   # scheme "Empa_Farben", accent 2
}
# Okabe-Ito colours as used in aquarel "scientific" (sky blue is #56B4DF
# there, #56B4E9 in the original set). Its 4th colour #4EB67F is left out:
# it is not Okabe-Ito and too close to bluish green.
OKABE_ITO = {
    "sky_blue": "#56B4DF",
    "vermilion": "#D55E00",
    "bluish_green": "#009E73",
    "orange": "#E69F00",
    "reddish_purple": "#CC79A7",
    "blue": "#0072B2",
    "yellow": "#F0E442",
}

# aquarel "boxy_light" palette (all 4 colours). Its red #FC6464 is used
# darkened (#C73139): with the original, S2 green and S3 red differ by only
# dE 3.6 for deuteranopes.
BOXY = {
    "teal": "#3C9797",
    "red": "#FC6464",
    "green": "#50C950",
    "orange": "#FCA964",
}

TEXT = "#000000"        # "Empa" dark 1
TEXT_LIGHT = "#5F5F5F"  # "Empa_Farben" accent 1 (footnotes, axes)
GRID = "#E7E6E6"
CARPET_EMPTY = "#FFFFFF"  # carpet cells without heating (Bea 10 Dec: white, not grey)        # "Empa" light 2


# =====================================================================
# Colour-space helpers (sRGB <-> OKLab, CIELAB L* for checks)
# =====================================================================
def _lin(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _gam(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - 0.055)


def _oklab_to_linear_rgb(L, a, b):
    l_ = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return np.array([
        +4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
        -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
        -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_,
    ])


def to_oklab(hex_: str) -> np.ndarray:
    r, g, b = _lin(to_rgb(hex_))
    l_ = np.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m_ = np.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s_ = np.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return np.array([
        0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
        1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
        0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_,
    ])


def from_oklab(lab) -> str:
    return to_hex(_gam(_oklab_to_linear_rgb(*lab)))


def with_lightness(hex_: str, L: float, chroma_scale: float = 1.0) -> str:
    """Same hue as hex_, OKLab lightness L (0-1), chroma scaled."""
    _, a, b = to_oklab(hex_)
    return from_oklab([L, a * chroma_scale, b * chroma_scale])


def oklch(L: float, C: float, hue_of: str) -> str:
    """Colour with lightness L, chroma C and the hue of `hue_of`.

    Chroma is reduced until the colour fits in sRGB, so the hue is kept.
    """
    _, a0, b0 = to_oklab(hue_of)
    h = np.arctan2(b0, a0)
    for c in np.linspace(C, 0, 80):
        rgb = _oklab_to_linear_rgb(L, c * np.cos(h), c * np.sin(h))
        if (rgb >= -1e-4).all() and (rgb <= 1 + 1e-4).all():
            return from_oklab([L, c * np.cos(h), c * np.sin(h)])
    return from_oklab([L, 0, 0])


def cielab_L(hex_: str) -> float:
    """CIELAB L* (0-100): perceived lightness, used to check the ramps."""
    r, g, b = _lin(to_rgb(hex_))
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return float(116 * np.cbrt(y) - 16 if y > 0.008856 else 903.3 * y)


# =====================================================================
# Role hues (Okabe-Ito), used for everything below
# =====================================================================
HUE = {
    "red": OKABE_ITO["vermilion"],
    "blue": OKABE_ITO["blue"],
    "sky": OKABE_ITO["sky_blue"],
    "green": OKABE_ITO["bluish_green"],
    "violet": OKABE_ITO["reddish_purple"],
    "orange": OKABE_ITO["orange"],
    "yellow": OKABE_ITO["yellow"],
    "grey": "#999999",  # Okabe-Ito has no grey; neutral mid grey
    "navy": with_lightness(OKABE_ITO["blue"], 0.32),          # dark Okabe blue
    "brown": with_lightness(OKABE_ITO["vermilion"], 0.35, 0.7),  # dark vermilion
}


# =====================================================================
# Scenarios and sites: hue x lightness
# =====================================================================
# Scenario hue = aquarel boxy_light colour (option C1, chosen by Bea 10 Dec).
# Before: 9 Dec Okabe-Ito #56B4DF / #009E73 / #D55E00;
#         until 9 Dec Empa vivid #0688CD / #029677 / #BE0000.
SCENARIO = {
    "S1": BOXY["teal"],                    # SME partnership
    "S2": BOXY["green"],                   # clinic group (low-flex reference)
    "S3": with_lightness(BOXY["red"], 0.55),  # research consortium; #C73139, darkened (CVD)
}
SCENARIO_LABEL = {
    "S1": "S1 SME partnership",
    "S2": "S2 Clinic group",
    "S3": "S3 Research consortium",
}

# Site lightness (OKLab L), ordered by climate: coldest = darkest.
# Heating degree days 20/12, base case: Zurich ~3070, Lausanne ~2530, Lugano ~2160.
SITE_LIGHTNESS = {"Zurich": 0.40, "Lausanne": 0.60, "Lugano": 0.80}
SITES = list(SITE_LIGHTNESS)


def _chroma(hex_: str) -> float:
    _, a, b = to_oklab(hex_)
    return float(np.hypot(a, b))


# Text in scenario colour (titles, axis labels): the light Okabe-Ito colours
# (sky blue) are hard to read as text, so same hue at OKLab L 0.48.
SCENARIO_TEXT = {sc: oklch(0.48, _chroma(c), c) for sc, c in SCENARIO.items()}


def scenario_site_color(scenario: str, site: str) -> str:
    """Colour of one site within one scenario: scenario hue, site lightness."""
    c = SCENARIO[scenario]
    return oklch(SITE_LIGHTNESS[site], _chroma(c), c)


# Figures with sites only, i.e. inputs that are the same in every scenario
# (weather, building demand, tariffs): Okabe-Ito reddish purple, a hue no
# scenario uses, with the same site lightness as the scenario colours.
# Bea 10 Dec: kept purple over boxy orange. Until 9 Dec: Empa violet.
INPUT = OKABE_ITO["reddish_purple"]  # hue of scenario-independent inputs
SITE = {site: oklch(L, 0.10, INPUT) for site, L in SITE_LIGHTNESS.items()}

# Marker style per site for the "extremes" mode (filled / ring / half).
SITE_MARKER = {
    "Zurich": {"fillstyle": "full"},
    "Lausanne": {"fillstyle": "full", "markerfacecolor": "white"},
    "Lugano": {"fillstyle": "bottom", "markerfacecoloralt": "white"},
}

# =====================================================================
# Energy carriers (energy-flow figures only)
# =====================================================================
# Bea's rule (4 Dec): heat red, DHW blue ("water"), cooling navy. Electricity
# moves to orange (9 Dec) so it does not share the blue family with DHW/cooling.
CARRIER = {
    "electricity": HUE["orange"],
    "pv": HUE["yellow"],
    "grid_import": "#666666",  # darker than HUE grey: #999 matches it_load lightness (deutan)
    "heat": HUE["red"],
    "waste_heat": with_lightness(HUE["red"], 0.85, 0.5),  # heat family, pale (L 0.78 ~ electricity orange)
    "dhw": HUE["sky"],
    "cooling": HUE["navy"],
    "it_load": HUE["violet"],
    "storage": HUE["green"],
    "gas": HUE["brown"],
    "demand": TEXT,
}

# =====================================================================
# Qualitative palettes (other unordered categories)
# =====================================================================
# Assign in this order, never cycle. The first five are distinct for all
# readers; from the 6th on, add direct labels or split the figure.
QUAL = [
    HUE["blue"], HUE["red"], HUE["green"], HUE["orange"],
    HUE["sky"], HUE["violet"], HUE["yellow"], HUE["grey"],
]


def _light_partner(hex_: str) -> str:
    """Same hue, clearly lighter (OKLab L + 0.25, max 0.93), softer chroma."""
    return with_lightness(hex_, min(to_oklab(hex_)[0] + 0.25, 0.93), 0.55)


QUAL_PAIRED = [c for h in QUAL for c in (h, _light_partner(h))]


# =====================================================================
# Colormaps
# =====================================================================
def _ramp(stops, n=256, linear_lightness=True):
    """Interpolate hex stops in OKLab.

    With linear_lightness, hue and chroma follow the stops but lightness goes
    in a straight line from the first to the last stop (monotonic by
    construction). Without it, every stop is hit exactly (used to keep the
    exact Empa anchor inside single-hue ramps).
    """
    labs = np.array([to_oklab(s) for s in stops])
    x = np.linspace(0, 1, len(stops))
    out = []
    for t in np.linspace(0, 1, n):
        L, a, b = (np.interp(t, x, labs[:, k]) for k in range(3))
        if linear_lightness:
            L = labs[0, 0] + t * (labs[-1, 0] - labs[0, 0])
        out.append(from_oklab([L, a, b]))
    return out


def _match_lightness(hex_, target_hex, chroma_scale=1.0):
    """Hue of hex_, lightness tuned so its L* equals the L* of target_hex."""
    target, lo, hi = cielab_L(target_hex), 0.05, 0.99
    for _ in range(40):
        mid = (lo + hi) / 2
        if cielab_L(with_lightness(hex_, mid, chroma_scale)) < target:
            lo = mid
        else:
            hi = mid
    return with_lightness(hex_, (lo + hi) / 2, chroma_scale)


def _diverging(neg_hex, pos_hex, L_end, L_mid=0.72):
    """Both arms reach the same lightness, neutral light grey in the middle."""
    pos_end = with_lightness(pos_hex, L_end)
    pos_mid = with_lightness(pos_hex, L_mid, 0.8)
    return [_match_lightness(neg_hex, pos_end), _match_lightness(neg_hex, pos_mid, 0.8),
            GRID, pos_mid, pos_end]


L_LIGHT, L_DARK = 0.97, 0.28  # OKLab lightness at the ends of single-hue ramps
_SEQ = {
    f"empa_{k}": [with_lightness(HUE[k], L_LIGHT, 0.10), HUE[k],
                  with_lightness(HUE[k], L_DARK, 0.9)]
    for k in ("red", "blue", "green", "violet", "orange", "grey")
}
# navy is already very dark: pale -> medium navy -> Empa navy
_SEQ["empa_navy"] = [with_lightness(HUE["navy"], L_LIGHT, 0.15),
                     with_lightness(HUE["navy"], 0.62, 0.9), HUE["navy"]]
_MULTI = {
    "empa_heat": [HUE["brown"], HUE["red"], HUE["orange"], HUE["yellow"], "#FFF9D6"],
    "empa_cool": [HUE["navy"], HUE["blue"], HUE["sky"], "#E6F3FA"],
}
_DIV = {
    "empa_div": _diverging(HUE["navy"], HUE["red"], to_oklab(HUE["red"])[0]),
    "empa_div_cvd": _diverging(HUE["blue"], HUE["orange"], 0.45),
}

CMAPS: dict = {}
for _name, _stops in {**_SEQ, **_MULTI, **_DIV}.items():
    if _name in _DIV:  # each arm: linear lightness towards the neutral middle
        _colors = _ramp(_stops[:3], 128) + _ramp(_stops[2:], 128)[1:]
    else:
        _colors = _ramp(_stops, linear_lightness=_name not in _SEQ)
    CMAPS[_name] = LinearSegmentedColormap.from_list(_name, _colors)
    CMAPS[_name + "_r"] = CMAPS[_name].reversed()
CMAPS["empa_qual"] = ListedColormap(QUAL, name="empa_qual")
CMAPS["empa_paired"] = ListedColormap(QUAL_PAIRED, name="empa_paired")


def register() -> None:
    """Make the colormaps usable by name, e.g. cmap="empa_heat"."""
    import matplotlib

    for name, cmap in CMAPS.items():
        if name not in matplotlib.colormaps:
            matplotlib.colormaps.register(cmap, name=name)


# =====================================================================
# Matplotlib style
# =====================================================================
# Empa theme font is Calibri; fall back where it is not installed (Linux).
_FONTS = {f.name for f in font_manager.fontManager.ttflist}
FONT = "Calibri" if "Calibri" in _FONTS else "DejaVu Sans"

# Axes from aquarel "boxy_light" (10 Dec): full box, black spines and ticks,
# grid #AAAAAA (alpha 0.5, width 0.5), margins 0.02. Changed vs the theme:
# smaller ticks (theme 10 pt, sized for small printed figures), no minor ticks,
# font stays Calibri (theme: Arial). Grid is drawn per plot type in
# plotting.py (_fmt_ax), never on carpets/images, so axes.grid stays off here.
AXES_COLOR = TEXT       # boxy_light: spines and ticks black
GRID_COLOR = "#AAAAAA"  # boxy_light grid colour
STYLE = {
    "font.family": FONT,
    "font.size": 10,
    "axes.edgecolor": AXES_COLOR,
    "axes.labelcolor": TEXT,
    "axes.prop_cycle": cycler(color=list(SCENARIO.values()) + [BOXY["orange"],
                                                               OKABE_ITO["reddish_purple"]]),
    "axes.spines.top": True,
    "axes.spines.right": True,
    "axes.xmargin": 0.02,
    "axes.ymargin": 0.02,
    "axes.grid": False,
    "grid.color": GRID_COLOR,
    "grid.alpha": 0.5,
    "grid.linewidth": 0.5,
    "xtick.color": AXES_COLOR,
    "ytick.color": AXES_COLOR,
    "xtick.labelcolor": TEXT,
    "ytick.labelcolor": TEXT,
    "xtick.direction": "in",
    "ytick.direction": "in",
    "xtick.major.size": 4,
    "ytick.major.size": 4,
    "xtick.major.width": 0.8,
    "ytick.major.width": 0.8,
    "xtick.minor.visible": False,
    "ytick.minor.visible": False,
    "lines.linewidth": 1.6,
    "image.cmap": "empa_blue",
}
