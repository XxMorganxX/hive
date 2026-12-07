# Freelance translation: billing terms

- Each translator has a per-word rate for each language pair they work in
  (`vendors/translators.json`, euros per word).
- A job's word counts are split by our translation memory into new words, fuzzy matches and
  repeated segments:
  - new words are billed at 100% of the rate;
  - fuzzy matches at 60% of the rate;
  - repeated words at 25% of the rate.
- A job is billed in the month it was delivered (`delivered_on`), whatever month it came in.
- Cancelled jobs are not billed at all, even if work had started.
- Invoices are in euros. Add up the jobs and round the invoice total to the cent at the end.
