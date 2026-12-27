-- ZEVO Performance Hub: months loaded from an older sheet (e.g. CC DATA BANK).
-- overall_imported holds that sheet's Scorecard %, used as the month's overall until
-- all five ratings are entered in the hub. source names the sheet. Safe to run twice.
-- The data itself (agent names and scores) is kept out of this public repo.

alter table scorecard_scores add column if not exists overall_imported numeric(5,2) check (overall_imported between 0 and 100);
alter table scorecard_scores add column if not exists source text;
