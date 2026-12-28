Implement balances(events) in solution.py with the Python standard library.
Events is a list of triples (event_id, account, delta). Each triple is a tuple or list.
The first two fields are nonempty strings, and delta is an integer (not a boolean).
Apply each unique event_id once. Repeating an identical event has no effect.
Raise ValueError on conflicting uses of the same event_id or on invalid input.
Return a dictionary of total deltas by account, including zero balances.
Do not mutate the input or retain state between calls.
