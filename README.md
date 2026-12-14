# Job alerts (Hyderabad / remote, Java backend)

Runs `job_alert.py` (from github.com/perryvegehan/job-alert) on GitHub Actions and sends new
job postings to the ntfy app on your phone.

- `data/config.json`: role keywords, experience, locations, college and the companies to watch
- `data/state.json`: jobs already seen, so you are never alerted twice (updated by the workflow)
- `data/alerts.html`: every alert sent so far, with Apply and referral links
- `.github/workflows/job-alert.yml`: the hourly check

To change companies, edit `data/config.json` on GitHub (pencil icon) and commit.
