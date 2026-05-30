# FinanceCulture Index — African ICC Financial Resilience

Computes the **R index** of financial resilience of cultural and creative industries
(ICC) for 54 African countries, based on the model by Dombou et al. (2025), published
in *BOHR International Journal of Finance and Market Research*.

## Model

```
R = x_fin^α · x_dig^β · (x_AI · x_gov)^γ · x_mkt^δ
```

For edition 1: **α = β = γ = δ = 0.25** (equal weights). Elasticities will be
refined empirically in future editions.

## Dimensions

| Code | Dimension | Main sources |
|------|-----------|---------------|
| x_fin | Financial mobilization | WB, OECD, FC internal |
| x_dig | Digital infrastructure | WB ITU |
| x_AI  | AI readiness           | Oxford Insights |
| x_gov | Governance & IP        | WIPO, TI CPI, WB WGI |
| x_mkt | Cultural market scale  | UNCTAD, WB |

## Installation

```bash
git clone https://github.com/sycomore-cpu/financeculture-veille.git
cd financeculture-veille/index
pip install -r requirements.txt
```

## First run

```bash
export FC_API_URL=https://financeculture.fr
export FC_API_KEY=your_api_key
python main.py
```

Outputs are written to `output/`:

- `financeculture_raw_data.csv` — all raw indicators per country
- `financeculture_dimensions.csv` — the 5 normalized dimensions + R + rank
- `financeculture_index.json` — full JSON payload, ready for DB import
- `financeculture_data_quality_report.csv` — provenance and flags per indicator

## Quarterly update

Runs automatically every quarter via GitHub Actions
(`.github/workflows/quarterly_update.yml`). Can also be triggered manually
from the FinanceCulture admin panel or via:

```bash
gh workflow run quarterly_update.yml
```

## Filling `static_data.csv`

The file `index/static_data.csv` contains binary/qualitative indicators that
cannot be fetched from public APIs (e.g. "has a national ICC fund").
Edit it manually in any spreadsheet editor. Columns:

| Column | Type | Values |
|--------|------|--------|
| `has_national_icc_fund` | bool | 0 or 1 |
| `has_culture_ministry` | bool | 0 or 1 |
| `ratified_unesco_2005` | bool | 0 or 1 |
| `has_collective_management_society` | bool | 0 or 1 |
| `oif_member` | int | 0 (no), 1 (full), 2 (associated/observer) |
| `n_international_festivals` | int | estimated count |
| `n_public_icc_programs_score` | int | 0–10 |
| `afrihubs_count` | int | actual count of AfriHubs |
| `note` | text | optional justification |

## Methodology citation

> Dombou T., Sarr A. K., Ndiaye M. (2025).
> *Toward an Index of Financial Resilience of the African Cultural and Creative Industries.*
> BOHR International Journal of Finance and Market Research.

## License

The code is MIT. The compiled index data is published under CC-BY-4.0.
