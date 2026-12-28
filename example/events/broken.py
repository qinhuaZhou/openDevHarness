def balances(events):
    result = {}
    for key, account, delta in events:
        result[account] = result.get(account, 0) + delta
    return result
