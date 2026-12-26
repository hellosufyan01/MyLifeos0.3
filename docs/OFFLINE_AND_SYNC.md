# Offline use and synchronization

The server holds the records. A device without a connection keeps its changes and sends them later.

## What works offline

| | Phone app | Website |
|---|---|---|
| See saved records | Yes, the last ones loaded | No, only a page that is already open |
| Add records | Yes | Yes |
| Edit, complete, delete | Yes | On a page that is already open |
| Habit check-in, water | Yes | On a page that is already open |
| Reminders, recurring tasks, settings | Yes | No |
| Where it is kept | SQLite, encrypted | Browser storage, only unsent changes, not encrypted |

The website needs HTTPS or `localhost` for its offline page, because browsers require it. Bulk actions, templates, backups and account changes need a connection everywhere.

## When two devices change the same record

1. **Different fields:** the server combines both edits.
2. **The same field:** nothing is overwritten. The device shows both values and offers "Keep mine" or "Keep the server version". Keeping yours changes only the fields you edited.
3. **Edited here, deleted elsewhere:** the edit can be saved as a new record.
4. **Deleted here, edited elsewhere:** the newer version stays until the person confirms the delete.
5. **Deleted on both:** nothing to do.

A choice covers only the version that was shown. If the record changes again first, the question returns.

## Rules for the API

- Every change has an `operation_id`. Sending it again returns the first result, so a lost reply never creates a duplicate.
- An edit sends `expected`, the version it started from. With `merge: true` the server combines edits as above. Without it, any difference is refused with 409, as before.
- A 409 reply has `current` (the server's version) and, for records, `fields` (changed in both places). Sending the same edit with `reviewed` set to that version applies it.
- An id can be reused after a delete, so an edit is refused when the record's `created` time differs.

## Accounts

Unsent changes belong to the account that made them. The website never shows or sends them for another account, and keeps them after an expired session until that person signs in again. The phone app removes them when another account signs in. Signing out removes them, and the website asks first.

## Encryption on the phone

Cached records and unsent changes are encrypted with XChaCha20-Poly1305 (`@noble/ciphers`). The key is random and stays in Android Keystore or iOS Keychain. Data from earlier versions is encrypted on the first start. The server address, account email and app preferences are not encrypted. If the key is lost, the cache is loaded again from the server, and unsent changes are marked as unreadable.

## Tests

```sh
python -B -m unittest discover -s tests -p test_sync.py   # server rules
python -B tests/offline_check.py                          # website, two browsers, server stopped
cd mobile && npm test && npm run test:devices             # phone data layer, real server
```

`tests/android_check.py` also runs the app in an Android emulator, in airplane mode and after a restart. The app has not run on a physical phone yet.
