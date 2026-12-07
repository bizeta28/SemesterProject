# Formulation specs

One LaTeX spec per change, written and approved **before** any code or input
changes. Each spec has its `.tex` source and the compiled `.pdf` (both tracked;
LaTeX build files are git-ignored).

- `inputs/`: pre-processing of exogenous inputs (demands, prices, emission
  factors). No ehubx set, variable or constraint changes.
- `model/`: the energy-hub formulation (technologies, data-centre flexibility,
  objective, KPIs): sets, parameters, variables, constraints and objective terms.

Naming: `NN_short_name.tex` / `.pdf`. Numbers run across both folders in the
order the specs were written (01-04 are inputs; the next spec is 05).
