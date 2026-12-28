Implement solution.py using only Python standard library and SQLite.
init(path) creates accounts(phone TEXT) and events(phone TEXT) in a fresh database.
register(path, phone, verified) returns True only on successful creation.
Remove spaces and hyphens. Reject unverified or empty numbers with False.
Concurrent calls with the same normalized number must create exactly one account
and one event in a single transaction. Duplicate requests return False.
Use independent connections, close them, and do not swallow errors.
