# NCR Job Tracker

On macOS, double-click **Open Job Tracker.command**. The dashboard opens in your browser. Leave the window running while you use it; quit with Control-C or close the window. You'll need Python 3.9 or later and an internet connection. No packages or accounts are required.

Noida and Greater Noida are selected by default. Choose **Bangalore / Bengaluru**, **All Delhi NCR**, or **All locations** from the Location menu. A listing with offices in both regions appears in both filters. **New today** means first found by this tracker today, not necessarily posted today. **Open job** takes you to the employer. The bookmark saves a job; click the job title to mark it applied or leave a private note.

The tracker automatically checks once per India calendar day while open, and catches up the next time you launch it. It does not run when closed or when the Mac is off. Use **Refresh jobs** to run another check anytime.

## Resume matching

Choose **Add resume** to rank the existing employer results and subsequent refreshes by skill and role overlap. Text-based PDF (on macOS), DOCX and UTF-8 TXT are supported, up to 5 MB. Scanned PDFs without text are not supported. Only recognized skill and role labels are saved locally; the original file and full text are not kept. **Remove** clears the saved profile. A fit score is an estimate, not a screening decision.

The job board links use your resume's role focus and the selected location. Use the Role filter to choose a different search focus. Internshala uses its internship categories and searches Delhi for Delhi NCR. The All locations selection opens a nationwide search on external boards. The links send search terms, not your resume file or text. Sign in on the job board itself; the tracker does not collect passwords or import search results.

## Live sources

The default list in `sources.json` uses public employer feeds from Lever, Greenhouse, Ashby, Workable and SmartRecruiters. Add an entry with a company name, feed type and employer board ID to include another employer. Only explicit Delhi NCR or Bangalore location fields are accepted; national/remote-only listings are not included. Results are ranked by profile fit, not by likelihood of being hired. **Check experience** means the tracker did not verify an entry-level requirement.

LinkedIn, Naukri, Internshala and Indeed are browser links only and follow the selected location (the Delhi NCR link on Internshala searches Delhi). The tracker does not sign in, bypass blocks, invent listings or submit applications. Feed coverage is limited to the listed employers. Old saved and applied records remain available even if their source stops listing them. Notes and activity live in `data/jobs.db`.

## Terminal options

```sh
python3 main.py dashboard --open
python3 main.py scrape
python3 main.py source-status
python3 main.py export
python3 -m unittest -v
```
