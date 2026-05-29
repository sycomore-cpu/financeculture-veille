"""54 African countries with ISO-3 codes, names, AU regions and subregions."""

COUNTRIES = [
    # ── North Africa ──────────────────────────────────────────────────────────
    {"iso3":"DZA","name":"Algeria",              "name_fr":"Algérie",                "subregion":"North Africa"},
    {"iso3":"EGY","name":"Egypt",                "name_fr":"Égypte",                 "subregion":"North Africa"},
    {"iso3":"LBY","name":"Libya",                "name_fr":"Libye",                  "subregion":"North Africa"},
    {"iso3":"MAR","name":"Morocco",              "name_fr":"Maroc",                  "subregion":"North Africa"},
    {"iso3":"SDN","name":"Sudan",                "name_fr":"Soudan",                 "subregion":"North Africa"},
    {"iso3":"TUN","name":"Tunisia",              "name_fr":"Tunisie",                "subregion":"North Africa"},
    # ── West Africa ───────────────────────────────────────────────────────────
    {"iso3":"BEN","name":"Benin",                "name_fr":"Bénin",                  "subregion":"West Africa"},
    {"iso3":"BFA","name":"Burkina Faso",         "name_fr":"Burkina Faso",           "subregion":"West Africa"},
    {"iso3":"CPV","name":"Cabo Verde",           "name_fr":"Cabo Verde",             "subregion":"West Africa"},
    {"iso3":"CIV","name":"Côte d'Ivoire",        "name_fr":"Côte d'Ivoire",          "subregion":"West Africa"},
    {"iso3":"GMB","name":"Gambia",               "name_fr":"Gambie",                 "subregion":"West Africa"},
    {"iso3":"GHA","name":"Ghana",                "name_fr":"Ghana",                  "subregion":"West Africa"},
    {"iso3":"GIN","name":"Guinea",               "name_fr":"Guinée",                 "subregion":"West Africa"},
    {"iso3":"GNB","name":"Guinea-Bissau",        "name_fr":"Guinée-Bissau",          "subregion":"West Africa"},
    {"iso3":"LBR","name":"Liberia",              "name_fr":"Libéria",                "subregion":"West Africa"},
    {"iso3":"MLI","name":"Mali",                 "name_fr":"Mali",                   "subregion":"West Africa"},
    {"iso3":"MRT","name":"Mauritania",           "name_fr":"Mauritanie",             "subregion":"West Africa"},
    {"iso3":"NER","name":"Niger",                "name_fr":"Niger",                  "subregion":"West Africa"},
    {"iso3":"NGA","name":"Nigeria",              "name_fr":"Nigéria",                "subregion":"West Africa"},
    {"iso3":"SEN","name":"Senegal",              "name_fr":"Sénégal",                "subregion":"West Africa"},
    {"iso3":"SLE","name":"Sierra Leone",         "name_fr":"Sierra Leone",           "subregion":"West Africa"},
    {"iso3":"TGO","name":"Togo",                 "name_fr":"Togo",                   "subregion":"West Africa"},
    # ── East Africa ───────────────────────────────────────────────────────────
    {"iso3":"BDI","name":"Burundi",              "name_fr":"Burundi",                "subregion":"East Africa"},
    {"iso3":"COM","name":"Comoros",              "name_fr":"Comores",                "subregion":"East Africa"},
    {"iso3":"DJI","name":"Djibouti",             "name_fr":"Djibouti",               "subregion":"East Africa"},
    {"iso3":"ERI","name":"Eritrea",              "name_fr":"Érythrée",               "subregion":"East Africa"},
    {"iso3":"ETH","name":"Ethiopia",             "name_fr":"Éthiopie",               "subregion":"East Africa"},
    {"iso3":"KEN","name":"Kenya",                "name_fr":"Kenya",                  "subregion":"East Africa"},
    {"iso3":"MDG","name":"Madagascar",           "name_fr":"Madagascar",             "subregion":"East Africa"},
    {"iso3":"MWI","name":"Malawi",               "name_fr":"Malawi",                 "subregion":"East Africa"},
    {"iso3":"MUS","name":"Mauritius",            "name_fr":"Maurice",                "subregion":"East Africa"},
    {"iso3":"MOZ","name":"Mozambique",           "name_fr":"Mozambique",             "subregion":"East Africa"},
    {"iso3":"RWA","name":"Rwanda",               "name_fr":"Rwanda",                 "subregion":"East Africa"},
    {"iso3":"SYC","name":"Seychelles",           "name_fr":"Seychelles",             "subregion":"East Africa"},
    {"iso3":"SOM","name":"Somalia",              "name_fr":"Somalie",                "subregion":"East Africa"},
    {"iso3":"SSD","name":"South Sudan",          "name_fr":"Soudan du Sud",          "subregion":"East Africa"},
    {"iso3":"TZA","name":"Tanzania",             "name_fr":"Tanzanie",               "subregion":"East Africa"},
    {"iso3":"UGA","name":"Uganda",               "name_fr":"Ouganda",                "subregion":"East Africa"},
    {"iso3":"ZMB","name":"Zambia",               "name_fr":"Zambie",                 "subregion":"East Africa"},
    {"iso3":"ZWE","name":"Zimbabwe",             "name_fr":"Zimbabwe",               "subregion":"East Africa"},
    # ── Central Africa ────────────────────────────────────────────────────────
    {"iso3":"CMR","name":"Cameroon",             "name_fr":"Cameroun",               "subregion":"Central Africa"},
    {"iso3":"CAF","name":"Central African Rep.", "name_fr":"Rép. centrafricaine",    "subregion":"Central Africa"},
    {"iso3":"TCD","name":"Chad",                 "name_fr":"Tchad",                  "subregion":"Central Africa"},
    {"iso3":"COG","name":"Congo",                "name_fr":"Congo",                  "subregion":"Central Africa"},
    {"iso3":"COD","name":"Dem. Rep. Congo",      "name_fr":"Rép. dém. du Congo",     "subregion":"Central Africa"},
    {"iso3":"GNQ","name":"Equatorial Guinea",    "name_fr":"Guinée équatoriale",     "subregion":"Central Africa"},
    {"iso3":"GAB","name":"Gabon",                "name_fr":"Gabon",                  "subregion":"Central Africa"},
    {"iso3":"STP","name":"São Tomé & Príncipe",  "name_fr":"Sao Tomé-et-Príncipe",   "subregion":"Central Africa"},
    # ── Southern Africa ───────────────────────────────────────────────────────
    {"iso3":"AGO","name":"Angola",               "name_fr":"Angola",                 "subregion":"Southern Africa"},
    {"iso3":"BWA","name":"Botswana",             "name_fr":"Botswana",               "subregion":"Southern Africa"},
    {"iso3":"SWZ","name":"Eswatini",             "name_fr":"Eswatini",               "subregion":"Southern Africa"},
    {"iso3":"LSO","name":"Lesotho",              "name_fr":"Lesotho",                "subregion":"Southern Africa"},
    {"iso3":"NAM","name":"Namibia",              "name_fr":"Namibie",                "subregion":"Southern Africa"},
    {"iso3":"ZAF","name":"South Africa",         "name_fr":"Afrique du Sud",         "subregion":"Southern Africa"},
]

ISO3_SET     = {c["iso3"] for c in COUNTRIES}
ISO3_TO_INFO = {c["iso3"]: c for c in COUNTRIES}
SUBREGIONS   = list({c["subregion"] for c in COUNTRIES})
