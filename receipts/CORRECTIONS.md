# Corrections

Every receipt whose outcome changed after it was issued, and why. A receipt is replaced only through
`python notary.py issue CARD --correction "reason"`, which writes the line below. Wording changes and new program
versions that leave every outcome the same are not corrections; the nightly re-check reports them separately.

| Date | Claim | Was | Now | Reason |
| --- | --- | --- | --- | --- |
| 2027-01-01 | shinkaevolve-n26 | insufficient_spec | insufficient_spec | The verdict is unchanged. The note said the ThetaEvolve copy is not the packing ShinkaEvolve describes. That was too strong: its gaps fit the same arrangement with slightly smaller circles |
