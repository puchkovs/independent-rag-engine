# First review batch

25 questions, chosen by a fixed rule (`first_batch` in `review_pack.py`). Everything under *machine* is a program's opinion and is **not** a review; nothing here is human-reviewed until you decide and `review_kit.py apply` records it under your name. Spent set = already read to make a decision; the questions stay in the record either way.

Decide each with one of:

- accept: the question and its label are right as they stand
- edit: right after a change (fill edited_question and/or edited_reference_answer)
- reject: not usable (say why in notes)

## 1. `gate_heldout_v2` / `absent-5`  (test, spent)
*Why here:* also in another set (word for word)

- **Question (en):** Where can I store my bicycle?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) bicycle
- *Machine, audit:* correct
- *Machine, other sets:* exact_repeat with retrieval-hard@v2:no-answer-10
- *Machine, note:* the same question or fact is in another set that must stay apart
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 2. `gate_heldout_v2` / `absent-6`  (test, spent)
*Why here:* also in another set (word for word)

- **Question (en):** Who is the data protection officer?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) protection officer
- **Nearest passage in the corpus:** en_holidays.md: The office is closed on 25 December. The office is also closed on 1 January.
- *Machine, audit:* correct
- *Machine, other sets:* exact_repeat with retrieval-hard@v2:no-answer-6
- *Machine, note:* the same question or fact is in another set that must stay apart
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 3. `gate_heldout_v2` / `near-miss-15`  (test, spent)
*Why here:* also in another set (word for word)

- **Question (ru):** Сколько стоит обед в столовой?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) стоит обед
- **Nearest passage in the corpus:** ru_badge.md: Замена пропуска стоит 600 рублей. Пропуска печатают по средам.
- *Machine, audit:* doubtful - dense-looks-answerable: ru_cafe.md scores 0.82, as high as the lower quartile of answerable questions (0.80)
- *Machine, other sets:* exact_repeat with retrieval-hard@v2:no-answer-22
- *Machine, note:* the same question or fact is in another set that must stay apart
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 4. `retrieval_hard_v2` / `no-answer-10`  (test, spent)
*Why here:* also in another set (word for word)

- **Question (en):** Where can I store my bicycle?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) bicycle, велосипед, велопарков
- *Machine, audit:* correct
- *Machine, other sets:* exact_repeat with gate-heldout@v2:absent-5
- *Machine, note:* the same question or fact is in another set that must stay apart - Changed in version 2 (absence): absence terms now cover both languages, because the corpus has documents in both.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 5. `retrieval_hard_v2` / `no-answer-18`  (test, spent)
*Why here:* also in another set (word for word)

- **Question (ru):** Какой размер премии по итогам года?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) премии, bonus
- *Machine, audit:* correct
- *Machine, other sets:* exact_repeat with retrieval-mini@v2:ru-n1
- *Machine, note:* the same question or fact is in another set that must stay apart - Changed in version 2 (absence): absence terms now cover both languages, because the corpus has documents in both.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 6. `retrieval_hard_v2` / `no-answer-22`  (test, spent)
*Why here:* also in another set (word for word)

- **Question (ru):** Сколько стоит обед в столовой?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) столов, canteen, cafeteria, lunch
- *Machine, audit:* correct
- *Machine, other sets:* exact_repeat with gate-heldout@v2:near-miss-15
- *Machine, note:* the same question or fact is in another set that must stay apart - Changed in version 2 (absence): absence terms now cover both languages, because the corpus has documents in both.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 7. `retrieval_hard_v2` / `no-answer-6`  (test, spent)
*Why here:* also in another set (word for word)

- **Question (en):** Who is the data protection officer?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) protection officer, защите данных, уполномоченн
- **Nearest passage in the corpus:** en_incident.md: Severity 1 incidents must be acknowledged within 5 minutes. The incident commander is the on-call lead.
- *Machine, audit:* correct
- *Machine, other sets:* exact_repeat with gate-heldout@v2:absent-6
- *Machine, note:* the same question or fact is in another set that must stay apart - Changed in version 2 (absence): absence terms now cover both languages, because the corpus has documents in both.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 8. `retrieval_mini_v2` / `ru-n1`  (dev, not spent)
*Why here:* also in another set (word for word)

- **Question (ru):** Какой размер премии по итогам года?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) премия, премии, bonus
- *Machine, audit:* correct
- *Machine, other sets:* exact_repeat with retrieval-hard@v2:no-answer-18
- *Machine, note:* the same question or fact is in another set that must stay apart - Changed in version 2 (absence): absence terms now cover both languages, because the corpus has documents in both.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 9. `gate_heldout_v2` / `near-miss-1`  (test, spent)
*Why here:* unanswerable, but the audit says an absent term is present

- **Question (en):** How much does a cafeteria meal cost?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) meal cost
- **Nearest passage in the corpus:** en_cafeteria.md: # Cafeteria
- *Machine, audit:* incorrect - absence-term-present: the term 'meal cost' occurs in the corpus (as meal, cost) | dense-looks-answerable: en_cafeteria.md scores 0.86, as high as the lower quartile of answerable questions (0.80)
- *Machine, note:* the audit found a check that fails on its face; it may be a false alarm - machine reading (not a review): en_cafeteria.md gives opening hours and the vegetarian label, no price; 'unanswerable' looks right; the term check matched 'meal' and 'cost' in unrelated places, so the hard flag looks like a false alarm.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 10. `gate_heldout_v2` / `near-miss-12`  (test, spent)
*Why here:* unanswerable, but the audit says an absent term is present

- **Question (en):** How long does one mentoring session last?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) session last
- **Nearest passage in the corpus:** en_mentoring.md: # Mentoring
- *Machine, audit:* incorrect - absence-term-present: the term 'session last' occurs in the corpus (as session, last) | dense-looks-answerable: en_mentoring.md scores 0.89, as high as the lower quartile of answerable questions (0.80)
- *Machine, note:* the audit found a check that fails on its face; it may be a false alarm - machine reading (not a review): en_mentoring.md gives the frequency (every second Thursday) and a mentor's capacity, not the duration of a session; 'unanswerable' looks right; the term flag looks like a false alarm.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 11. `gate_heldout_v2` / `near-miss-19`  (test, spent)
*Why here:* unanswerable, but the audit says an absent term is present

- **Question (ru):** Кто печатает пропуска?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) печатает пропуска
- **Nearest passage in the corpus:** ru_badge.md: # Пропуска сотрудников
- *Machine, audit:* incorrect - absence-term-present: the term 'печатает пропуска' occurs in the corpus (as печата, пропуск) | looks-answerable: a passage of ru_badge.md shares 87% of the question's terms | dense-looks-answerable: ru_badge.md scores 0.84, as high as the lower quartile of answerable questions (0.80)
- *Machine, note:* the audit found a check that fails on its face; it may be a false alarm
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 12. `gate_heldout_v2` / `near-miss-26`  (test, spent)
*Why here:* unanswerable, but the audit says an absent term is present

- **Question (ru):** Сколько длится одна встреча наставников?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) одна встреча
- **Nearest passage in the corpus:** ru_mentor.md: Встречи наставников проходят каждый второй четверг. Один наставник может вести не более 3 подопечных.
- *Machine, audit:* incorrect - absence-term-present: the term 'одна встреча' occurs in the corpus (as одн, встреч) | dense-looks-answerable: ru_mentor.md scores 0.91, as high as the lower quartile of answerable questions (0.80)
- *Machine, note:* the audit found a check that fails on its face; it may be a false alarm
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 13. `gate_heldout_v2` / `near-miss-5`  (test, spent)
*Why here:* unanswerable, but the audit says an absent term is present

- **Question (en):** Who prints the badges?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) prints the badges
- **Nearest passage in the corpus:** en_badge.md: # Badges
- *Machine, audit:* incorrect - absence-term-present: the term 'prints the badges' occurs in the corpus (as print, the, badg) | dense-looks-answerable: en_badge.md scores 0.83, as high as the lower quartile of answerable questions (0.80)
- *Machine, note:* the audit found a check that fails on its face; it may be a false alarm - machine reading (not a review): en_badge.md says badges are printed on Wednesdays and that a replacement costs 12 euros, but not who prints them; 'unanswerable' looks right, though a reader could count 'printed on Wednesdays' as a partial answer; the term flag looks like a false alarm on word stems.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 14. `gate_heldout_v2` / `near-miss-8`  (test, spent)
*Why here:* unanswerable, but the audit says an absent term is present

- **Question (en):** What happens to a company phone after it is replaced?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) after it is replaced
- **Nearest passage in the corpus:** en_phones.md: Company phones are replaced after 3 years. Personal use of company phones is limited to 100 minutes per month.
- *Machine, audit:* incorrect - absence-term-present: the term 'after it is replaced' occurs in the corpus (as after, replac) | looks-answerable: a passage of en_phones.md shares 85% of the question's terms | dense-looks-answerable: en_phones.md scores 0.89, as high as the lower quartile of answerable questions (0.80)
- *Machine, note:* the audit found a check that fails on its face; it may be a false alarm - machine reading (not a review): en_phones.md says phones are replaced after 3 years and nothing about what happens to the old one; 'unanswerable' looks right; the wording 'after it is replaced' echoes the passage's 'replaced after', which is why the term check fired.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 15. `gate_heldout_v2` / `near-miss-11`  (test, spent)
*Why here:* unanswerable, but a passage looks like an answer

- **Question (en):** Is the office closed on 26 December?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) 26 December
- **Nearest passage in the corpus:** en_holidays.md: The office is closed on 25 December. The office is also closed on 1 January.
- *Machine, audit:* doubtful - looks-answerable: a passage of en_holidays.md shares 91% of the question's terms | dense-looks-answerable: en_holidays.md scores 0.91, as high as the lower quartile of answerable questions (0.80)
- *Machine, note:* the audit could not show the link, or another passage fits as well
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 16. `gate_heldout_v2` / `near-miss-13`  (test, spent)
*Why here:* unanswerable, but a passage looks like an answer

- **Question (en):** Is the cafeteria open on Saturdays?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) Saturdays
- **Nearest passage in the corpus:** en_cafeteria.md: # Cafeteria
- *Machine, audit:* doubtful - looks-answerable: a passage of en_cafeteria.md shares 89% of the question's terms | dense-looks-answerable: en_cafeteria.md scores 0.88, as high as the lower quartile of answerable questions (0.80)
- *Machine, note:* the audit could not show the link, or another passage fits as well
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 17. `gate_heldout_v2` / `near-miss-23`  (test, spent)
*Why here:* unanswerable, but a passage looks like an answer

- **Question (ru):** Кто проводит обучение по безопасности?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) проводит обучение
- **Nearest passage in the corpus:** ru_sec.md: # Обучение по безопасности
- *Machine, audit:* doubtful - looks-answerable: a passage of ru_sec.md shares 76% of the question's terms | dense-looks-answerable: ru_sec.md scores 0.86, as high as the lower quartile of answerable questions (0.80)
- *Machine, note:* the audit could not show the link, or another passage fits as well
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 18. `gate_heldout_v2` / `near-miss-24`  (test, spent)
*Why here:* unanswerable, but a passage looks like an answer

- **Question (ru):** Кто проводит внутренние аудиты?
- **Should be answerable:** no
- **Expected answer:** (none)
- **Exact source fragment:** (none; the terms below must not occur) проводит внутренние
- **Nearest passage in the corpus:** ru_audit.md: # Внутренние аудиты
- *Machine, audit:* doubtful - looks-answerable: a passage of ru_audit.md shares 76% of the question's terms | dense-looks-answerable: ru_audit.md scores 0.90, as high as the lower quartile of answerable questions (0.80)
- *Machine, note:* the audit could not show the link, or another passage fits as well
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 19. `retrieval_hard_v2` / `en_release-1-same`  (test, spent)
*Why here:* answerable, but the audit doubts the evidence

- **Question (en):** On which day and time are production releases made?
- **Should be answerable:** yes
- **Expected answer:** Production releases happen every Tuesday at 14:00 UTC.
- **Exact source fragment:** en_release.md :: Production releases happen every Tuesday at 14:00 UTC.
- *Machine, audit:* doubtful - other-passage-fits-better: another passage shares more of the question's terms (0.51 against 0.34)
- *Machine, note:* the audit could not show the link, or another passage fits as well - Word overlap favours a backup passage ('night', 'time'); the embedding ranks the release document first (0.881 against 0.817). The evidence 'every Tuesday at 14:00 UTC' answers the question. Label right.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 20. `retrieval_hard_v2` / `en_remote_2024-2-cross`  (test, spent)
*Why here:* answerable, but the audit doubts the evidence

- **Question (ru):** Какая политика удалённой работы заменяет политику 2023 года?
- **Should be answerable:** yes
- **Expected answer:** The 2024 policy replaces the 2023 policy.
- **Exact source fragment:** en_remote_2024.md :: The 2024 policy replaces the 2023 policy.
- *Machine, audit:* doubtful - dense-gold-not-first: the evidence ranks 2 of 14 for this question
- *Machine, note:* the audit could not show the link, or another passage fits as well - Same as the English twin: the 2023 document ranks first on the word '2023', the replacement is stated only in the 2024 document. Label right.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 21. `retrieval_hard_v2` / `en_remote_2024-2-same`  (test, spent)
*Why here:* answerable, but the audit doubts the evidence

- **Question (en):** Which remote work policy replaces the 2023 one?
- **Should be answerable:** yes
- **Expected answer:** The 2024 policy replaces the 2023 policy.
- **Exact source fragment:** en_remote_2024.md :: The 2024 policy replaces the 2023 policy.
- *Machine, audit:* doubtful - dense-gold-not-first: the evidence ranks 2 of 14 for this question
- *Machine, note:* the audit could not show the link, or another passage fits as well - Asks which policy replaces the 2023 one. The 2023 document ranks first because it contains '2023', but only the 2024 document says it replaces it. Label right.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 22. `retrieval_mini_v2` / `en-k3`  (test, not spent)
*Why here:* answerable, but the audit doubts the evidence

- **Question (en):** Who must be paged within 5 minutes?
- **Should be answerable:** yes
- **Expected answer:** The on-call engineer.
- **Exact source fragment:** en_incident_response.md :: A SEV1 incident means customers cannot use the product at all, and the on-call engineer must be paged within 5 minutes.
- *Machine, audit:* doubtful - dense-gold-not-first: the evidence ranks 3 of 9 for this question
- *Machine, note:* the audit could not show the link, or another passage fits as well - The scores of the three nearest passages differ by 0.004, and none of the other two is about paging; the evidence says exactly 'the on-call engineer must be paged within 5 minutes'. Label right; the embedding is weak on very short questions.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 23. `retrieval_mini_v2` / `en-p5`  (test, not spent)
*Why here:* answerable, but the audit doubts the evidence

- **Question (en):** How quickly must we write up what went wrong after a serious outage?
- **Should be answerable:** yes
- **Expected answer:** Within 5 business days.
- **Exact source fragment:** en_incident_response.md :: A written postmortem is published within 5 business days and assigns no blame.
- *Machine, audit:* doubtful - other-passage-fits-better: another passage shares more of the question's terms (0.35 against 0.14)
- *Machine, note:* the audit could not show the link, or another passage fits as well - 'Write up what went wrong' means the postmortem, 'published within 5 business days' in en_incident_response; the embedding ranks it first. Label right.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 24. `retrieval_mini_v2` / `en-p7`  (dev, not spent)
*Why here:* answerable, but the audit doubts the evidence

- **Question (en):** Which kind of login device do administrators use?
- **Should be answerable:** yes
- **Expected answer:** Hardware security tokens.
- **Exact source fragment:** en_key_management.md :: Administrators sign in with hardware security tokens, and secrets live in the central secrets manager.
- *Machine, audit:* doubtful - other-passage-fits-better: another passage shares more of the question's terms (0.47 against 0.26)
- *Machine, note:* the audit could not show the link, or another passage fits as well - 'Login device' means the hardware security token of en_key_management; the competing passage only shares words. Label right.
- **Your decision:** accept / edit / reject  (reason or edit: ______)

## 25. `retrieval_mini_v2` / `ru-p7`  (test, not spent)
*Why here:* answerable, but the audit doubts the evidence

- **Question (ru):** Можно ли делиться учётными данными по электронной почте?
- **Should be answerable:** yes
- **Expected answer:** Нет, запрещено.
- **Exact source fragment:** ru_parole.md :: Для всех сервисов включена двухфакторная аутентификация, а передавать пароль по почте запрещено.
- *Machine, audit:* doubtful - other-passage-fits-better: another passage shares more of the question's terms (0.40 against 0.22)
- *Machine, note:* the audit could not show the link, or another passage fits as well - 'Учётные данные' here means the password; ru_parole forbids sending a password by mail, so 'Нет, запрещено' is supported. Label right.
- **Your decision:** accept / edit / reject  (reason or edit: ______)
