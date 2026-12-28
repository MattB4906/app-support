# StageDoor programmes

[Actions](https://github.com/MattB4906/app-support/actions/workflows/stagedoor.yml) checks public theatre programmes daily at 04:23 UTC and on changes to this updater. The job also supports a manual run from main. The app reads [one file](https://mattb4906.github.io/app-support/stagedoor/shows.json) for all towns, and finds a new town there without an app update. No AI, Mac, user request or seller account is involved.

The read-only job runs offline tests, checks existing performances and adds shows with identifiable public dates and show-specific ticket links. It ignores descriptions, images, cast, tracking and price data. It skips uncertain new entries. Public ticket buttons do not guarantee remaining seats.

## Each town for itself

Every town has its own check date, minimum confirmation rate and change limits. A town that cannot be checked keeps its last good programme with its old date, for each run up to 14 days, and the others are published. In a town of `houses/`, each theatre is also judged for itself: one that suddenly shows less than 60 % of its known runs counts as broken, and its runs stay for up to 14 days. The same holds for runs that are missing while any page of the theatre gave no answer: only a programme read without gaps takes a run away. pending.json keeps the last confirmation of every such run, so refreshing the rest of the town cannot extend that. Cancelled and expired entries are removed. The run stops without publishing only if no town could be checked or the whole file is invalid. After 25 minutes it asks no further pages and publishes what it has. It ends in red, after publishing, when a town has not been checked for more than four days or is missing.

A second job validates the data, commits only the programme and its pending dates, requests a Pages build if needed and checks the public URL. A concurrent change to the updater or list stops publication. See the run summary for exceptions.

`milano` and `roma` stay first in the file, and the date at the top is the older of these two: version 1.1 (5) reads only that date.

## Adding a town

1. Read the theatre's robots.txt and terms. Leave out houses that refuse, ask for written consent or block automatic requests.
2. Add `houses/<town>.py` with the same names as `houses/newyork.py`: ID, TOWN, PAGES, TICKETS, DELAYS, NOTES, SOURCES. PAGES and TICKETS hold one exact form of address per host. robots.txt is read again on every run.
   A house in another place than the town, such as Pasadena, names it as the last value of `venue`: the app shows it.
3. `python3 try_town.py <town>` reads it without publishing. Compare every run with the theatre's page.
4. Add saved examples to test_refresh.py, run `python3 credits.py` for the support page, then the tests.

Keep the id of a town and of a theatre for ever: the app remembers shows by them.

## Running it

From this directory, install the Beautiful Soup version in the workflow, run python3 -m unittest, then python3 refresh.py in a clean checkout. Use a fresh temporary directory for STAGEDOOR_CACHE for each independent run. The temporary cache is for the current run only. Treat page layout changes and new seasons as reasons to verify the selectors. Do not retry refusals or replace a missing date with a guess.

## Lotteries and rush tickets

stagedoor/lotteries.json is written by hand. No script reads or changes the offers: the operators do not allow it. Only a person opens their pages. For every entry looked at again, set `checked` to that day, then run `python3 lotteries_check.py ../../stagedoor/lotteries.json` and the tests. A null price or hour means that no official page states it, never a guess. Link to official pages; Telecharge and Broadway in Hollywood only to their front page.

The daily job ends in red once an entry has not been checked for 35 days. The app hides its price and hours after 45 days and the entry after 120.
