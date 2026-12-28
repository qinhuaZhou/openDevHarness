def balances(events):
    if not isinstance(events, list):
        raise ValueError
    seen, totals = {}, {}
    for row in events:
        if not isinstance(row, (tuple, list)) or len(row) != 3:
            raise ValueError
        key, account, delta = row
        if not all(isinstance(s, str) and s for s in (key, account)) or type(delta) is not int:
            raise ValueError
        if key in seen:
            if seen[key] != (account, delta):
                raise ValueError
            continue
        seen[key] = (account, delta)
        totals[account] = totals.get(account, 0) + delta
    return totals
