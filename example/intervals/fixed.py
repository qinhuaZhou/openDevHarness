def merge_windows(windows):
    if not isinstance(windows, list):
        raise ValueError
    pairs = []
    for item in windows:
        if (not isinstance(item, (list, tuple)) or len(item) != 2
                or any(type(x) is not int for x in item) or item[0] >= item[1]):
            raise ValueError
        pairs.append(tuple(item))
    merged = []
    for start, end in sorted(pairs):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged
