"""Checks of src/plotting.py. Run from the repository root:  pytest tests/"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import plotting  # noqa: E402
import prep  # noqa: E402


@pytest.mark.parametrize("encoding", ["extremes", "labels"])
def test_plot_all(tmp_path, monkeypatch, encoding):
    monkeypatch.setattr(plotting, "SITE_ENCODING", encoding)
    plotting.main(out=tmp_path)
    names = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.png"))
    # grid CO2 needs the git-ignored Electricity Maps files: only there if fetched
    names = [n for n in names if not n.startswith("01_inputs/grid_co2/")]
    v = prep.BASE_VARIANT
    expected = [f"01_inputs/weather/{v}/{k}.png" for k in ("air_temperature", "ghi", "mean_days")]
    expected += ["00_style/palette_colormaps.png", "00_style/palette_semantic.png"]
    heat = f"{v}_{prep.HEAT_MODEL}"  # one folder per building model (main())
    expected += [f"01_inputs/heat_demand/{heat}/{k}.png" for k in (
        "energy_balance", "monthly_demand", "typical_weeks_zurich", "sensitivity_heating_zurich",
        "energy_signature_zurich", "load_duration_zurich", "carpet_heating_zurich")]
    expected += [f"01_inputs/heat_demand/{v}/model_comparison_zurich.png"]
    expected += [f"01_inputs/heat_demand/{heat}/annual_demand_{s}.png" for s in ("S1", "S2", "S3")]
    expected += [f"01_inputs/electricity_demand/{k}.png" for k in ("electricity_week",)]
    expected += [f"01_inputs/electricity_prices/{k}.png" for k in (
        "price_components", "price_week", "demand_charge_S1_zurich")]
    expected += [f"01_inputs/hp_cop/{v}/{k}.png" for k in (
        "cop_hourly", "cop_carpet_zurich", "cop_sensitivities")]
    expected += [f"01_inputs/chiller_eer/{v}/{k}.png" for k in (
        "eer_hourly", "eer_shape", "eer_sensitivities")]
    assert names == sorted(expected)
    assert (tmp_path / "03_report").is_dir()


def test_figure_dir_clear(tmp_path):
    d = plotting.figure_dir(tmp_path, "02_results", "case", "S1")
    (d / "old.png").write_bytes(b"")
    (d / "notes.txt").write_text("keep")
    plotting.figure_dir(tmp_path, "02_results", "case", "S1", clear=True)
    assert not (d / "old.png").exists() and (d / "notes.txt").exists()


def test_unknown_encoding(monkeypatch):
    import matplotlib.pyplot as plt

    monkeypatch.setattr(plotting, "SITE_ENCODING", "markers")
    fig, ax = plt.subplots()
    with pytest.raises(ValueError):
        plotting._plot_site_line(ax, [0, 1], [0, 1], "Zurich", "#000000")
    plt.close(fig)


def test_heating_with_restores_prep():
    """Sensitivity overrides must not leak into the base case."""
    before = prep.N_INF_DIVISOR
    q = plotting._heating_with("S1", "SMA", prep.BASE_VARIANT, N_INF_DIVISOR=10.0)
    assert prep.N_INF_DIVISOR == before
    base = prep.simulate_heat_demand("S1", "SMA")[1]["q_sim_H_kWh_m2a"]
    assert q > base  # more infiltration -> more heating


@pytest.mark.parametrize("model", ["1R1C", "5R1C"])
def test_energy_balance_closes(monkeypatch, model):
    """Heat in = heat out over the year, up to the change in stored heat."""
    monkeypatch.setattr(prep, "HEAT_MODEL", model)
    runs = plotting.load_heat_demand(prep.BASE_VARIANT)
    prof, p = runs[("S2", "Zurich")]
    T_amb = prep.load_meteoswiss("SMA")["T_amb_degC"].to_numpy()
    f = plotting._energy_balance(prof, p, T_amb)
    gains = f["internal"] + f["solar"] + f["heating"]
    losses = sum(f[k] for k in ("walls", "windows", "roof", "floor", "air", "cooling"))
    assert abs(gains - losses) < 0.5  # [kWh/m2a]
