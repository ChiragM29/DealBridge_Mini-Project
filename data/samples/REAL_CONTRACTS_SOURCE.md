# The real contracts among the Contract check samples

The three files whose names start with "REAL" in `data/samples/contracts/` are real commercial contracts, unchanged. Companies filed them with the
US Securities and Exchange Commission (SEC EDGAR, exhibits to their reports), and The Atticus Project collected them in CUAD v1 (Contract
Understanding Atticus Dataset), with labels by lawyers: https://www.atticusprojectai.org/cuad, data at https://zenodo.org/records/4595826.
Licence: CC BY 4.0 (free to share and use with credit). Parts marked [***] were left out by the companies themselves (confidential treatment).
They are US contracts, so the checker rightly flags foreign law (K12) for an Indian buyer. `eval_cuad.py` scores the checker on all of CUAD.

| File here | Original CUAD file |
|---|---|
| REAL - Supply Agreement - Agape ATP Corporation (US SEC filing, CUAD).txt | AgapeAtpCorp_20191202_10-KA_EX-10.1_11911128_EX-10.1_Supply Agreement.txt |
| REAL - Distributor Agreement - Blackboxstocks Inc (US SEC filing, CUAD).txt | BLACKBOXSTOCKSINC_08_05_2014-EX-10.1-DISTRIBUTOR AGREEMENT.txt |
| REAL - Support and Maintenance Agreement - XACCT Technologies (US SEC filing, CUAD).txt | XACCT Technologies, Inc.SUPPORT AND MAINTENANCE AGREEMENT.txt |
