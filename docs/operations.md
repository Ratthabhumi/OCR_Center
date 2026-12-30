# Operator guide

For the person who runs OCR_Center for a small trusted team. Commands work on Linux, macOS and in
Git Bash on Windows, in the folder with `docker-compose.yml`.

## 1. Install

Follow [install.md](install.md). For a pilot, use a clone of the repository: the backup scripts are in it.

```bash
git clone https://github.com/Ratthabhumi/OCR_Center.git && cd OCR_Center
cp .env.pilot.example .env
```

The build downloads the OpenThai model, so the first one can take ten minutes or more.

## 2. Configure

Edit `.env` before the first start.

| Setting | What to do |
|---|---|
| `OCR_DB_PASSWORD` | Choose one now, letters and digits only. PostgreSQL stores it in its volume, so changing this line later is not enough. Empty means the built-in password, which is public in `docker-compose.yml`. Leave it empty only for an install that was started without one |
| `OCR_API_KEYS` | One `key:team` pair per team, separated by commas. Make a key with `openssl rand -hex 32`. Needed as soon as anyone else can reach the service |
| `OCR_SECOND_READ` | Tesseract reads each page too and fills in numbers and English words OpenThai left out. Remove the line to leave it out |
| `OCR_FORMULAS`, `WITH_FORMULAS` | Read formulas as LaTeX. Pages take several seconds longer and need about 1 GB more memory. Remove both lines to leave it out |
| `OCR_ENGINE`, `WITH_OPENTHAI`, `OCR_VERSION` | Leave them as they are. OpenThai reads, and Tesseract takes a page OpenThai cannot read ([why](benchmark.md#recommendation)) |

People in one team see the same documents. Teams never see each other's. A key does not say which
person used it. Users enter the key in the web page once.

The service answers only on this computer. To let others in, put a reverse proxy with **HTTPS** in
front and set `OCR_ALLOWED_HOSTS` to its host name. Without HTTPS, keys and documents cross the
network readable.

## 3. Start and stop

```bash
docker compose up -d --build   # start
docker compose ps              # both services should be running
docker compose down            # stop, keep all data
```

Check <http://localhost:8000/health>: it shows the version, `"engine":{"name":"openthai"`, the
fallback engine and whether keys are on.
After a crash or a power cut, unfinished documents are read again at the next start.
**`docker compose down -v` deletes every document.**

## 4. Back up

```bash
scripts/backup.sh /media/backup-disk/ocr-2026-12-23
scripts/restore.sh --check /media/backup-disk/ocr-2026-12-23
```

The app stops for a moment. The folder must be new. `INFO` in it says when it was made, by which
version and how many documents it has. `--check` compares every file with its checksum and changes nothing.

- The backup has the originals, results, corrections and history. It does **not** have `.env`: keep a copy of that apart.
- It is **not encrypted**. Put it on an encrypted disk (BitLocker, LUKS, FileVault).
- Do not put it in the repository folder.

**On a schedule.** Nothing is scheduled unless you do it, and the script never uploads or deletes
anything. To keep copies off this machine, use a folder on another disk or a mounted network share.
On Linux, add this line with `crontab -e`:

```
0 2 * * * cd /home/me/OCR_Center && scripts/backup.sh /mnt/nas/ocr-$(date +\%F) >> /home/me/ocr-backup.log 2>&1
```

On Windows, make a Task Scheduler task that runs the following. I have not tested this one as a scheduled task:

```
"C:\Program Files\Git\bin\bash.exe" -lc "cd /c/path/to/OCR_Center && scripts/backup.sh /d/ocr-$(date +%F)"
```

Look at the log now and then: a line `BACKUP FAILED` means that folder is not usable.

**How long to keep them.** You decide, and you delete old ones by hand. I suggest 7 daily and 4 weekly
ones. A document deleted in the app stays in older backups until you delete those too.

## 5. Restore

Only into an install without documents. The script refuses anything else.

```bash
docker compose up -d --build
scripts/restore.sh /media/backup-disk/ocr-2026-12-23
```

A backup from an older version works; tables that version did not have are added at the start. Try a
restore once before you depend on the backups: a second clone with `COMPOSE_PROJECT_NAME=trial` and
`OCR_PORT=8001` in its `.env` does not touch the real install.

## 6. Update

```bash
scripts/backup.sh /media/backup-disk/before-update
git pull && docker compose up -d --build
```

The database is updated at the start. There is no way back to an older version except restoring the
backup with that version.

**From a Tesseract install to OpenThai.** Do the backup first. Then add these lines to `.env`, keep your
password and keys, and run the update:

```
OCR_ENGINE=openthai
WITH_OPENTHAI=1
OCR_FORMULAS=true
WITH_FORMULAS=1
OCR_VERSION=pilot
```

If you never had a `.env`, use `.env.pilot.example` and leave `OCR_DB_PASSWORD` empty, because the database
was started with the built-in password. Stored documents keep their text; press **Read again** on the ones
you want OpenThai to read.

## 7. When something is wrong

| What you see | What to do |
|---|---|
| The page does not open | `docker compose ps`, then `docker compose logs --tail 50 app` |
| "password authentication failed" in the log | `OCR_DB_PASSWORD` was changed after the first start. Put the old one back |
| 401, or the page asks for a key | The key is not in `OCR_API_KEYS`. After changing `.env`, run `docker compose up -d` |
| 403 `host_not_allowed` | Open the page as `localhost`, or set `OCR_ALLOWED_HOSTS` |
| A document stays "Waiting to be read" | One is read at a time. Check the log for the page it is on |
| A document failed | The reason is on its page. The original is still stored: press **Read again** |
| "Reading again did not work" | The earlier result is still in use. The reason is under Details |
| "the service stopped every time it read this document" | It probably needs more memory than the machine has. Try a smaller image |
| Much text is missing | Details shows which engine read each page. If it was Tesseract, switch to OpenThai (section 6), then **Read again**. The earlier text is kept |
| "OpenThai found no text" or "failed" on a page | Tesseract read that page instead. Compare it with the original |
| "OpenThai left out 2, added from Tesseract" | Compare the listed numbers and words with the original. They were added in the place where Tesseract saw them |
| The log says "no OpenThai model" and the app restarts | The image was built without it. Set the three lines in section 6 and run `docker compose up -d --build` |
| Disk full | Delete documents you do not need, and move old backups away |

## Personal data

- Documents, text and corrections stay on this machine. The app sends nothing to other services.
- Nothing is deleted automatically, except in [demo mode](demo.md). Decide how long you keep documents.
- Deleting a document removes the original, every OCR result, corrections and their history at once.
  Copies in backups stay until you delete those.
- Files and database are not encrypted by the app. Use disk encryption.
- If the documents hold personal data, the law that covers you (in Thailand, PDPA) applies to you as
  the operator. This guide is not legal advice.
