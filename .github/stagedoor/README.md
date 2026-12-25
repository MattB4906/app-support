# StageDoor programmes

[Actions](https://github.com/MattB4906/app-support/actions/workflows/stagedoor.yml) checks public theatre programmes daily at 04:23 UTC and on changes to this updater. The job also supports a manual run from main. The app reads [one file](https://mattb4906.github.io/app-support/stagedoor/shows.json) for both cities. No AI, Mac, user request or seller account is involved.

The read-only job runs offline tests, checks existing performances and adds shows with identifiable public dates and show-specific ticket links. It ignores descriptions, images, cast, tracking and price data. It skips uncertain new entries. Some venues only support rechecking existing entries. Public ticket buttons do not guarantee remaining seats.

Each city has its own minimum confirmation rate and change limits. A failed check leaves the previous publication in place. The pending file records the last verification of individual entries that could not be confirmed, so refreshing the rest of the city cannot extend their 14-day allowance. Confirmed cancellations and expired entries are removed. A second job validates the data, commits only the programme and its pending dates, requests a Pages build if needed and checks the public URL. A concurrent change to the updater or list stops publication. See the run summary for exceptions.

From this directory, install the Beautiful Soup version in the workflow, run python3 -m unittest, then python3 refresh.py in a clean checkout. Use a fresh temporary directory for STAGEDOOR_CACHE for each independent run. The temporary cache is for the current run only. Treat page layout changes and new seasons as reasons to verify the selectors. Do not retry refusals or replace a missing date with a guess.
