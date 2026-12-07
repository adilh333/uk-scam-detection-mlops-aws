"""Fields the scoring request must carry.

History aggregates are the caller's responsibility. There is no feature store
in this stack; the research feature code only checks that the aggregates are
present and then applies the same formulas as training.
"""

from __future__ import annotations

REQUIRED_FIELDS = (
    "amount_gbp",
    "timestamp",
    "account_open_date",
    "cop_result",
    "is_new_payee",
    "on_beneficiary_list",
    "prior_payments_to_payee",
    "customer_median_amount",
    "customer_amount_std",
    "customer_prior_txn_count",
    "txn_count_1h",
    "txn_count_24h",
    "txn_count_7d",
    "amount_sum_24h",
    "days_since_prev_txn",
    "payee_prior_payers",
    "max_name_similarity",
    "is_micro_business",
    "is_known_biller",
    "balance_before_gbp",
)
