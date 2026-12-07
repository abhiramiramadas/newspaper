# The Daily Abby

**A newspaper that writes and prints itself every morning, for exactly one reader.**

### → [Read today's edition](https://abhiramiramadas.github.io/newspaper/)

[![The Daily Abby front page](docs/preview.png)](https://abhiramiramadas.github.io/newspaper/)

Every day at 05:17 IST, a GitHub Action pulls stories from news feeds and YouTube channels I follow. Gemini ranks and rewrites them into short articles, and the result is laid out as a newspaper with a web edition and a printable PDF. Each edition gets saved to a dated archive, so the homepage doubles as a back catalogue.

## How it works

1. **Collect.** `sources.json` lists the RSS feeds and YouTube channels, each assigned to a section.
2. **Pick and write.** `scripts/build_issue.py` scores stories against my interests in `preferences.json` (topic weights, reading length, max stories). Gemini then writes the headline, standfirst and body for each pick.
3. **Lay out.** Jinja renders `app/template.html` into the edition, and Playwright prints it to PDF.
4. **Archive.** The edition is saved to `output/editions/YYYY-MM-DD/`, and `app/archive_template.html` rebuilds the homepage as a searchable list of past issues.
5. **Publish.** The workflow commits `output/` back to `main` and deploys it to GitHub Pages.

The workflow has two time slots, because GitHub sometimes delays or drops scheduled runs. Whichever slot runs first builds the day's paper, and the other one skips.

## Make your own

1. Fork the repo and add a `GEMINI_API_KEY` secret (**Settings → Secrets → Actions**).
2. Set **Settings → Actions → General → Workflow permissions** to **Read and write**.
3. Turn on Pages with **GitHub Actions** as the source.
4. Edit `preferences.json` (masthead, timezone, interests) and `sources.json` (feeds).
5. Run **Actions → Daily Abby → Run workflow**.

To build locally:

```bash
pip install -r requirements.txt
playwright install chromium
GEMINI_API_KEY=... python scripts/build_issue.py
```

## Stack

Python · feedparser · Gemini · Jinja2 · Playwright · GitHub Actions · GitHub Pages
