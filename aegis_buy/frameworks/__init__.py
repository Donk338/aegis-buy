"""Agent-framework integrations for aegis-buy.

Install extras:  pip install aegis-buy[langchain]  or  aegis-buy[crewai]

    from aegis_buy.frameworks.langchain_tools import get_aegis_tools
    from aegis_buy.frameworks.crewai_tools import get_aegis_tools

Each returns 4 tools: aegis_discover (free), aegis_trust_check,
aegis_paid_get, aegis_procure — all spend-capped by a local SpendPolicy
(env: AEGIS_BUYER_KEY, AEGIS_MAX_PER_CALL_USD=0.05, AEGIS_MAX_PER_DAY_USD=1.00,
AEGIS_MIN_TIER=provisional).
"""
